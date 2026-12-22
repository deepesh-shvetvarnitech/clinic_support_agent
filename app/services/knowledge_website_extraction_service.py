from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpcore
import httpx
from bs4 import BeautifulSoup
from httpcore._backends.anyio import AnyIOBackend
from httpcore._backends.base import AsyncNetworkBackend

logger = logging.getLogger(__name__)

MAX_DOWNLOAD_BYTES = 5 * 1024 * 1024
MAX_REDIRECTS = 3
MAX_EXTRACTED_CHARACTERS = 200_000

REQUEST_TIMEOUT_SECONDS = 20.0
DNS_TIMEOUT_SECONDS = 5.0
OVERALL_EXTRACTION_TIMEOUT_SECONDS = 60.0

REDIRECT_STATUSES = {301, 302, 303, 307, 308}

ALLOWED_PORTS = {
    "http": 80,
    "https": 443,
}

REMOVED_HTML_ELEMENTS = [
    "script",
    "style",
    "noscript",
    "svg",
    "canvas",
    "nav",
    "footer",
    "header",
    "form",
    "aside",
    "iframe",
    "button",
]


class WebsiteExtractionError(Exception):
    """Raised when secure website extraction fails."""


@dataclass(frozen=True)
class WebsiteExtractionResult:
    title: str
    content_text: str
    final_url: str
    fetched_at: datetime


def _validate_url(url: str) -> tuple[str, str, int]:
    """Validate URL structure, scheme, credentials and port."""

    try:
        parsed = urlsplit(url)

        scheme = parsed.scheme.lower()
        hostname = parsed.hostname

        if scheme not in ALLOWED_PORTS:
            raise WebsiteExtractionError("Only HTTP and HTTPS websites are allowed.")

        if not hostname:
            raise WebsiteExtractionError("Website hostname is missing.")

        if parsed.username is not None or parsed.password is not None:
            raise WebsiteExtractionError("URLs containing credentials are not allowed.")

        port = parsed.port or ALLOWED_PORTS[scheme]

        if port != ALLOWED_PORTS[scheme]:
            raise WebsiteExtractionError("Non-standard website ports are not allowed.")

        hostname = hostname.rstrip(".").lower()

        if not hostname:
            raise WebsiteExtractionError("Invalid website hostname.")

        try:
            ipaddress.ip_address(hostname)
        except ValueError:
            try:
                hostname = hostname.encode("idna").decode("ascii")
            except UnicodeError as exc:
                raise WebsiteExtractionError(
                    "Invalid international domain name."
                ) from exc

        # Normalize authority using the validated hostname.
        if ":" in hostname:
            authority = f"[{hostname}]"
        else:
            authority = hostname

        normalized_url = urlunsplit(
            (
                scheme,
                authority,
                parsed.path or "/",
                parsed.query,
                "",
            )
        )

        return normalized_url, hostname, port

    except WebsiteExtractionError:
        raise

    except ValueError as exc:
        raise WebsiteExtractionError("Invalid website URL.") from exc


def _validate_public_ip(value: str) -> str:
    """Reject all IP addresses that are not globally routable."""

    try:
        address = ipaddress.ip_address(value)
    except ValueError as exc:
        raise WebsiteExtractionError(
            "Website resolved to an invalid IP address."
        ) from exc

    if not address.is_global:
        raise WebsiteExtractionError(
            "Private or non-public website IP addresses are blocked."
        )

    return str(address)


async def _resolve_public_ip(
    hostname: str,
    port: int,
) -> str:
    """
    Resolve DNS, validate every returned address and prefer IPv4.

    IPv4 is preferred because the current Docker network does not
    have working IPv6 connectivity.
    """

    try:
        try:
            address = ipaddress.ip_address(hostname)
        except ValueError:
            address = None

        if address is not None:
            return _validate_public_ip(str(address))

        loop = asyncio.get_running_loop()

        records = await asyncio.wait_for(
            loop.getaddrinfo(
                hostname,
                port,
                family=socket.AF_UNSPEC,
                type=socket.SOCK_STREAM,
            ),
            timeout=DNS_TIMEOUT_SECONDS,
        )

        addresses = {record[4][0] for record in records}

        if not addresses:
            raise WebsiteExtractionError(
                "Website hostname did not resolve to an IP address."
            )

        # Reject the entire hostname if even one DNS answer is non-public.
        validated = [_validate_public_ip(address) for address in addresses]

        ipv4_addresses = sorted(
            address
            for address in validated
            if ipaddress.ip_address(address).version == 4
        )

        if ipv4_addresses:
            return ipv4_addresses[0]

        # IPv6 fallback for networks where IPv6 is available.
        return sorted(validated)[0]

    except WebsiteExtractionError:
        raise

    except asyncio.TimeoutError as exc:
        raise WebsiteExtractionError("Website DNS lookup timed out.") from exc

    except OSError as exc:
        raise WebsiteExtractionError("Unable to resolve website hostname.") from exc


class PinnedNetworkBackend(AsyncNetworkBackend):
    """Connect to a prevalidated IP while preserving the original hostname."""

    def __init__(
        self,
        hostname: str,
        pinned_ip: str,
    ) -> None:
        self.hostname = hostname
        self.pinned_ip = pinned_ip
        self.backend = AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> Any:
        if host.rstrip(".").lower() != self.hostname:
            raise WebsiteExtractionError("Unexpected hostname in network connection.")

        return await self.backend.connect_tcp(
            host=self.pinned_ip,
            port=port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options: Any = None,
    ) -> Any:
        raise WebsiteExtractionError("Unix socket connections are not allowed.")

    async def sleep(self, seconds: float) -> None:
        await self.backend.sleep(seconds)


class PinnedHTTPTransport(httpx.AsyncHTTPTransport):
    """HTTPX transport using a DNS-pinned HTTP Core connection pool."""

    def __init__(
        self,
        hostname: str,
        pinned_ip: str,
    ) -> None:
        super().__init__(
            verify=True,
            trust_env=False,
            http1=True,
            http2=False,
            retries=0,
        )

        ssl_context = ssl.create_default_context()

        # Keep original hostname for HTTP Host header and TLS SNI.
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=ssl_context,
            max_connections=1,
            max_keepalive_connections=0,
            retries=0,
            network_backend=PinnedNetworkBackend(
                hostname=hostname,
                pinned_ip=pinned_ip,
            ),
        )


def _extract_html_text(html: str) -> tuple[str, str]:
    """Extract page title and readable text from HTML."""

    soup = BeautifulSoup(html, "html.parser")

    title = ""

    if soup.title:
        title = soup.title.get_text(
            " ",
            strip=True,
        )

    for element in soup.find_all(REMOVED_HTML_ELEMENTS):
        element.decompose()

    main_content = soup.find("main") or soup.find("article")

    if main_content is None:
        main_content = soup.body or soup

    text = main_content.get_text(
        separator=" ",
        strip=True,
    )

    text = " ".join(text.split())

    if not text:
        raise WebsiteExtractionError("Website did not contain extractable text.")

    return (
        title[:500],
        text[:MAX_EXTRACTED_CHARACTERS],
    )


async def _extract_website_text_internal(
    url: str,
) -> WebsiteExtractionResult:
    """
    Securely download and extract website content.

    Automatic redirects and environment proxies are disabled.
    Every redirect receives fresh URL and DNS validation.
    """

    current_url = url

    for redirect_number in range(MAX_REDIRECTS + 1):
        normalized_url, hostname, port = _validate_url(current_url)

        pinned_ip = await _resolve_public_ip(
            hostname,
            port,
        )

        transport = PinnedHTTPTransport(
            hostname=hostname,
            pinned_ip=pinned_ip,
        )

        redirect_url: str | None = None
        extracted_html: str | None = None

        timeout = httpx.Timeout(
            REQUEST_TIMEOUT_SECONDS,
            connect=10.0,
        )

        try:
            async with httpx.AsyncClient(
                transport=transport,
                timeout=timeout,
                follow_redirects=False,
                trust_env=False,
                headers={
                    "User-Agent": "ClinicKnowledgeBot/1.0",
                    "Accept": "text/html,application/xhtml+xml",
                },
            ) as client:
                async with client.stream(
                    "GET",
                    normalized_url,
                ) as response:
                    if response.status_code in REDIRECT_STATUSES:
                        location = response.headers.get("location")

                        if not location:
                            raise WebsiteExtractionError(
                                "Website redirect did not provide a destination."
                            )

                        if redirect_number >= MAX_REDIRECTS:
                            raise WebsiteExtractionError(
                                "Maximum website redirects exceeded."
                            )

                        redirect_url = urljoin(
                            normalized_url,
                            location,
                        )

                    elif response.status_code != 200:
                        raise WebsiteExtractionError(
                            f"Website returned HTTP {response.status_code}."
                        )

                    else:
                        content_type = response.headers.get(
                            "content-type",
                            "",
                        ).lower()

                        if not (
                            "text/html" in content_type
                            or "application/xhtml+xml" in content_type
                        ):
                            raise WebsiteExtractionError(
                                "Website response is not HTML."
                            )

                        content_length = response.headers.get("content-length")

                        if content_length:
                            try:
                                if int(content_length) > MAX_DOWNLOAD_BYTES:
                                    raise WebsiteExtractionError(
                                        "Website download exceeds the size limit."
                                    )
                            except ValueError as exc:
                                raise WebsiteExtractionError(
                                    "Invalid website content length."
                                ) from exc

                        body = bytearray()

                        # Count decoded bytes to prevent compressed
                        # responses from bypassing the size limit.
                        async for chunk in response.aiter_bytes():
                            body.extend(chunk)

                            if len(body) > MAX_DOWNLOAD_BYTES:
                                raise WebsiteExtractionError(
                                    "Website download exceeds the size limit."
                                )

                        encoding = response.encoding or "utf-8"

                        extracted_html = bytes(body).decode(
                            encoding,
                            errors="replace",
                        )

        except WebsiteExtractionError:
            raise

        except httpx.TimeoutException as exc:
            raise WebsiteExtractionError("Website request timed out.") from exc

        except httpx.HTTPError as exc:
            raise WebsiteExtractionError("Unable to download website content.") from exc

        except UnicodeError as exc:
            raise WebsiteExtractionError("Unable to decode website content.") from exc

        finally:
            await transport.aclose()

        if redirect_url is not None:
            _, redirect_hostname, _ = _validate_url(redirect_url)

            if redirect_hostname != hostname:
                raise WebsiteExtractionError(
                    "Redirects to another hostname are not allowed."
                )

            current_url = redirect_url
            continue

        if extracted_html is None:
            raise WebsiteExtractionError("Website content could not be extracted.")

        title, content_text = _extract_html_text(extracted_html)

        logger.info(
            "Website extraction successful: hostname=%s, characters=%s",
            hostname,
            len(content_text),
        )

        return WebsiteExtractionResult(
            title=title,
            content_text=content_text,
            final_url=normalized_url,
            fetched_at=datetime.now(timezone.utc),
        )

    raise WebsiteExtractionError("Website extraction failed.")


async def extract_website_text(
    url: str,
) -> WebsiteExtractionResult:
    """
    Extract website content with a strict overall time limit.

    DNS resolution, HTTP requests, redirects and HTML extraction
    are included in the overall timeout.
    """

    try:
        return await asyncio.wait_for(
            _extract_website_text_internal(url),
            timeout=OVERALL_EXTRACTION_TIMEOUT_SECONDS,
        )

    except asyncio.TimeoutError as exc:
        raise WebsiteExtractionError(
            "Website extraction exceeded the overall time limit."
        ) from exc

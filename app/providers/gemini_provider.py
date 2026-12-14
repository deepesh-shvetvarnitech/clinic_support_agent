

import asyncio
import logging

from google import genai
from google.genai import types

from app.ai.interfaces import LLMResult
from app.core.config import settings

logger = logging.getLogger(__name__)


class GeminiProvider:
    """Google Gemini implementation of the common LLM interface."""

    def __init__(self) -> None:
        if not settings.gemini_api_key:
            raise ValueError(
                "GEMINI_API_KEY is not configured in environment variables."
            )

        self.client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options=types.HttpOptions(
                timeout=int(settings.llm_timeout_seconds * 1000)
            ),
        )

    async def generate_response(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
    ) -> LLMResult:
        """Generate a response with retry handling and token tracking."""

        system_instruction = None
        contents = []

        for message in messages:
            role = message.get("role")
            content = message.get("content", "")

            if not content.strip():
                continue

            if role == "system":
                system_instruction = (
                    f"{system_instruction}\n{content}"
                    if system_instruction
                    else content
                )
            elif role == "assistant":
                contents.append(
                    types.Content(
                        role="model",
                        parts=[types.Part.from_text(text=content)],
                    )
                )
            elif role == "user":
                contents.append(
                    types.Content(
                        role="user",
                        parts=[types.Part.from_text(text=content)],
                    )
                )

        if not contents:
            raise ValueError("At least one user message is required.")

        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=temperature,
            max_output_tokens=settings.llm_max_tokens,
        )

        max_attempts = settings.llm_max_retries + 1

        for attempt in range(max_attempts):
            try:
                response = await self.client.aio.models.generate_content(
                    model=settings.llm_model,
                    contents=contents,
                    config=config,
                )

                response_text = response.text

                if not response_text or not response_text.strip():
                    raise ValueError("Gemini returned an empty response.")

                usage = response.usage_metadata

                return LLMResult(
                    content=response_text.strip(),
                    provider="gemini",
                    model=settings.llm_model,
                    prompt_tokens=(
                        usage.prompt_token_count if usage else 0
                    ),
                    completion_tokens=(
                        usage.candidates_token_count if usage else 0
                    ),
                    total_tokens=(
                        usage.total_token_count if usage else 0
                    ),
                )

            except Exception as exc:
                status_code = getattr(exc, "code", None)

                retryable = (
                    isinstance(exc, (TimeoutError, asyncio.TimeoutError))
                    or status_code in (408, 429, 500, 502, 503, 504)
                )

                if not retryable or attempt == max_attempts - 1:
                    logger.exception(
                        "Gemini request failed. Retryable=%s",
                        retryable,
                    )
                    raise

                delay = 2**attempt
                logger.warning(
                    "Temporary Gemini error. Retrying in %s seconds.",
                    delay,
                )
                await asyncio.sleep(delay)

        raise RuntimeError("Gemini request failed after all retries.")

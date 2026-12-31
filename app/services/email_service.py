import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger(__name__)


def send_email_sync(
    to_email: str,
    subject: str,
    body: str,
) -> None:
    """Send an email using configured SMTP credentials."""

    required_settings = [
        settings.smtp_host,
        settings.smtp_username,
        settings.smtp_password,
        settings.smtp_from_email,
    ]

    if not all(required_settings):
        raise RuntimeError("SMTP email settings are not configured")

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.smtp_from_email
    message["To"] = to_email
    message.set_content(body)

    with smtplib.SMTP(
        settings.smtp_host,
        settings.smtp_port,
        timeout=20,
    ) as server:
        if settings.smtp_use_tls:
            server.starttls()

        server.login(
            settings.smtp_username,
            settings.smtp_password,
        )
        server.send_message(message)

    # Never log recipient addresses, tokens, or message contents.
    logger.info("Email successfully sent")



import logging
import smtplib

from app.core.celery_app import celery_app
from app.core.config import settings
from app.services.email_service import send_email_sync

logger = logging.getLogger(__name__)


@celery_app.task(
    name="app.tasks.email_tasks.send_verification_email_task",
    autoretry_for=(smtplib.SMTPException, OSError),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def send_verification_email_task(to_email: str, token: str) -> str:
    subject = f"Verify your email - {settings.app_name}"

    instructions = (
        "Open your API Swagger page: http://127.0.0.1:8000/docs\n"
        "Find POST /api/v1/auth/verify-email.\n"
        "Use this JSON request body:\n"
        f'{{"token": "{token}"}}'
    )

    body = (
        f"Hello,\n\n"
        f"Please verify your email using these instructions:\n\n"
        f"{instructions}\n\n"
        f"This verification token expires in "
        f"{settings.verification_token_expire_minutes} minutes.\n\n"
        "If you did not request this email, please ignore it.\n"
    )

    send_email_sync(to_email, subject, body)

    logger.info("Verification email sent to %s", to_email)
    return "Verification email sent"


@celery_app.task(
    name="app.tasks.email_tasks.send_password_reset_email_task",
    autoretry_for=(smtplib.SMTPException, OSError),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def send_password_reset_email_task(to_email: str, token: str) -> str:
    subject = f"Password reset - {settings.app_name}"

    instructions = (
        "Open your API Swagger page: http://127.0.0.1:8000/docs\n"
        "Find POST /api/v1/auth/reset-password.\n"
        "Use this JSON request body:\n"
        f'{{"token": "{token}", '
        '"new_password": "YourNewSecurePassword123"}}'
    )

    body = (
        f"Hello,\n\n"
        "We received a request to reset your password.\n\n"
        f"Follow these instructions:\n\n{instructions}\n\n"
        f"This reset token expires in "
        f"{settings.password_reset_token_expire_minutes} minutes.\n\n"
        "If you did not request a password reset, ignore this email.\n"
    )

    send_email_sync(to_email, subject, body)

    logger.info("Password reset email sent to %s", to_email)
    return "Password reset email sent"

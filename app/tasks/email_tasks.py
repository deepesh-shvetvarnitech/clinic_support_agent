import asyncio
import logging
import smtplib

from sqlalchemy import select

from app.core.celery_app import celery_app
from app.core.config import settings
from app.db.session import AsyncSessionLocal, engine
from app.models import Lead, User
from app.services.email_delivery_service import (
    delete_email_delivery_token,
    get_email_delivery_token,
)
from app.services.email_service import send_email_sync

logger = logging.getLogger(__name__)


async def _get_lead_email_context(lead_id: int) -> dict | None:
    """Load minimum required lead and recipient details."""

    try:
        async with AsyncSessionLocal() as db:
            lead = await db.scalar(
                select(Lead).where(
                    Lead.id == lead_id,
                    Lead.is_confirmed.is_(True),
                )
            )

            if lead is None:
                return None

            customer = await db.get(User, lead.user_id)

            if customer is None:
                return None

            admin_result = await db.scalars(
                select(User.email).where(
                    User.role == "admin",
                    User.is_active.is_(True),
                )
            )

            return {
                "lead_id": lead.id,
                "customer_email": customer.email,
                "customer_name": customer.full_name,
                "enquiry_type": lead.enquiry_type,
                "status": lead.status,
                "admin_emails": list(admin_result.all()),
            }
    finally:
        # Celery tasks use asyncio.run(); dispose pooled async connections
        # before the event loop closes.
        await engine.dispose()


def _load_context(lead_id: int) -> dict | None:
    return asyncio.run(_get_lead_email_context(lead_id))


@celery_app.task(
    name="app.tasks.email_tasks.send_lead_confirmation_email_task",
    autoretry_for=(smtplib.SMTPException, OSError),
    retry_backoff=True,
    retry_jitter=True,
    retry_kwargs={"max_retries": 3},
)
def send_lead_confirmation_email_task(lead_id: int) -> str:
    context = _load_context(lead_id)

    if context is None:
        logger.warning(
            "Lead confirmation email skipped: lead/customer unavailable "
            "for lead_id=%s",
            lead_id,
        )
        return "Lead or customer not found"

    subject = f"Enquiry confirmation - {settings.app_name}"
    body = (
        f"Hello {context['customer_name']},\n\n"
        "Your clinic enquiry has been successfully confirmed.\n\n"
        f"Enquiry reference: {context['lead_id']}\n"
        f"Enquiry type: {context['enquiry_type']}\n"
        f"Current status: {context['status']}\n\n"
        "Our clinic team will review your enquiry.\n\n"
        "Thank you."
    )

    send_email_sync(context["customer_email"], subject, body)

    logger.info(
        "Lead confirmation email sent for lead_id=%s",
        lead_id,
    )
    return "Lead confirmation email sent"


@celery_app.task(
    name="app.tasks.email_tasks.send_admin_lead_notification_task",
    autoretry_for=(smtplib.SMTPException, OSError),
    retry_backoff=True,
    retry_jitter=True,
    retry_kwargs={"max_retries": 3},
)
def send_admin_lead_notification_task(lead_id: int) -> str:
    context = _load_context(lead_id)

    if context is None:
        logger.warning(
            "Admin lead notification skipped: lead/customer unavailable "
            "for lead_id=%s",
            lead_id,
        )
        return "Lead or customer not found"

    if not context["admin_emails"]:
        logger.warning(
            "No active admin recipients found for lead_id=%s",
            lead_id,
        )
        return "No active admin recipients"

    subject = f"New clinic enquiry - Lead #{lead_id}"
    body = (
        "A new customer enquiry has been confirmed.\n\n"
        f"Lead ID: {lead_id}\n"
        f"Customer: {context['customer_name']}\n"
        f"Customer email: {context['customer_email']}\n"
        f"Enquiry type: {context['enquiry_type']}\n"
        f"Status: {context['status']}\n\n"
        "Please review the lead in the admin panel."
    )

    for admin_email in context["admin_emails"]:
        send_email_sync(admin_email, subject, body)

    logger.info(
        "Admin lead notification sent for lead_id=%s recipient_count=%s",
        lead_id,
        len(context["admin_emails"]),
    )
    return "Admin lead notifications sent"


@celery_app.task(
    name="app.tasks.email_tasks.send_lead_status_email_task",
    autoretry_for=(smtplib.SMTPException, OSError),
    retry_backoff=True,
    retry_jitter=True,
    retry_kwargs={"max_retries": 3},
)
def send_lead_status_email_task(
    lead_id: int,
    previous_status: str,
    new_status: str,
) -> str:
    context = _load_context(lead_id)

    if context is None:
        logger.warning(
            "Lead status email skipped: lead/customer unavailable "
            "for lead_id=%s",
            lead_id,
        )
        return "Lead or customer not found"

    subject = f"Enquiry status updated - {settings.app_name}"
    body = (
        f"Hello {context['customer_name']},\n\n"
        "There is an update to your clinic enquiry.\n\n"
        f"Enquiry reference: {lead_id}\n"
        f"Previous status: {previous_status}\n"
        f"New status: {new_status}\n\n"
        "Please contact the clinic if you need further information."
    )

    send_email_sync(context["customer_email"], subject, body)

    logger.info(
        "Lead status email sent for lead_id=%s",
        lead_id,
    )
    return "Lead status email sent"



@celery_app.task(
    name="app.tasks.email_tasks.send_verification_email_task",
    autoretry_for=(smtplib.SMTPException, OSError),
    retry_backoff=True,
    retry_jitter=True,
    retry_kwargs={"max_retries": 3},
)
def send_verification_email_task(
    to_email: str,
    delivery_ref: str,
) -> str:
    token = asyncio.run(get_email_delivery_token(delivery_ref))

    if not token:
        logger.warning("Verification email token unavailable or expired")
        return "Verification token unavailable or expired"

    subject = f"Verify your email - {settings.app_name}"

    instructions = (
        "Open your API Swagger page: http://127.0.0.1:8000/docs\\n"
        "Find POST /api/v1/auth/verify-email.\\n"
        "Use this JSON request body:\\n"
        f'{{"token": "{token}"}}'
    )

    body = (
        "Hello,\\n\\n"
        "Please verify your email using these instructions:\\n\\n"
        f"{instructions}\\n\\n"
        f"This verification token expires in "
        f"{settings.verification_token_expire_minutes} minutes.\\n\\n"
        "If you did not request this email, please ignore it.\\n"
    )

    send_email_sync(to_email, subject, body)
    asyncio.run(delete_email_delivery_token(delivery_ref))

    logger.info("Verification email task completed")
    return "Verification email sent"


@celery_app.task(
    name="app.tasks.email_tasks.send_password_reset_email_task",
    autoretry_for=(smtplib.SMTPException, OSError),
    retry_backoff=True,
    retry_jitter=True,
    retry_kwargs={"max_retries": 3},
)
def send_password_reset_email_task(
    to_email: str,
    delivery_ref: str,
) -> str:
    token = asyncio.run(get_email_delivery_token(delivery_ref))

    if not token:
        logger.warning("Password reset email token unavailable or expired")
        return "Password reset token unavailable or expired"

    subject = f"Password reset - {settings.app_name}"

    instructions = (
        "Open your API Swagger page: http://127.0.0.1:8000/docs\\n"
        "Find POST /api/v1/auth/reset-password.\\n"
        "Use this JSON request body:\\n"
        f'{{"token": "{token}", '
        '"new_password": "YourNewSecurePassword123"}}'
    )

    body = (
        "Hello,\\n\\n"
        "We received a request to reset your password.\\n\\n"
        f"Follow these instructions:\\n\\n{instructions}\\n\\n"
        f"This reset token expires in "
        f"{settings.password_reset_token_expire_minutes} minutes.\\n\\n"
        "If you did not request a password reset, ignore this email.\\n"
    )

    send_email_sync(to_email, subject, body)
    asyncio.run(delete_email_delivery_token(delivery_ref))

    logger.info("Password reset email task completed")
    return "Password reset email sent"

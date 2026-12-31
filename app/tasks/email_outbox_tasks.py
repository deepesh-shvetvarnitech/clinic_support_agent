import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, or_, select

from app.core.celery_app import celery_app
from app.db.session import AsyncSessionLocal, engine
from app.models import EmailOutbox, Lead, User
from app.services.email_service import send_email_sync

logger = logging.getLogger(__name__)

BATCH_SIZE = 20
MAX_RETRIES = 5
LOCK_DURATION_MINUTES = 5
BASE_RETRY_DELAY_SECONDS = 60
MAX_RETRY_DELAY_SECONDS = 3600


async def _claim_pending_emails() -> list[dict[str, Any]]:
    """Claim due emails safely, including jobs with expired locks."""

    now = datetime.now(timezone.utc)
    locked_until = now + timedelta(minutes=LOCK_DURATION_MINUTES)

    async with AsyncSessionLocal() as db:
        result = await db.scalars(
            select(EmailOutbox)
            .where(
                or_(
                    and_(
                        EmailOutbox.status == "pending",
                        EmailOutbox.next_attempt_at <= now,
                    ),
                    and_(
                        EmailOutbox.status == "processing",
                        EmailOutbox.locked_until <= now,
                    ),
                )
            )
            .order_by(EmailOutbox.id)
            .limit(BATCH_SIZE)
            .with_for_update(skip_locked=True)
        )

        rows = list(result.all())
        claimed = []

        for row in rows:
            row.status = "processing"
            row.locked_until = locked_until

            claimed.append(
                {
                    "id": row.id,
                    "event_type": row.event_type,
                    "recipient_email": row.recipient_email,
                    "payload": dict(row.payload or {}),
                    "locked_until": locked_until,
                }
            )

        await db.commit()

    if claimed:
        logger.info(
            "Claimed email outbox batch: count=%s",
            len(claimed),
        )

    return claimed


async def _build_email_content(
    event_type: str,
    payload: dict[str, Any],
) -> tuple[str, str]:
    """Build email subject and body using database records."""

    lead_id = payload.get("lead_id")

    if not isinstance(lead_id, int):
        raise ValueError("Invalid lead ID in email outbox payload")

    async with AsyncSessionLocal() as db:
        lead = await db.scalar(
            select(Lead).where(
                Lead.id == lead_id,
                Lead.is_confirmed.is_(True),
            )
        )

        if lead is None:
            raise ValueError("Confirmed lead not found")

        customer = await db.get(User, lead.user_id)

        if customer is None:
            raise ValueError("Lead customer not found")

        if event_type == "lead_confirmation_customer":
            subject = "Clinic enquiry confirmation"

            body = (
                f"Hello {customer.full_name},\n\n"
                "Your clinic enquiry has been successfully confirmed.\n\n"
                f"Enquiry reference: {lead.id}\n"
                f"Enquiry type: {lead.enquiry_type}\n"
                f"Current status: {lead.status}\n\n"
                "Our clinic team will review your enquiry.\n\n"
                "Thank you."
            )

        elif event_type == "lead_confirmation_admin":
            subject = f"New clinic enquiry - Lead #{lead.id}"

            body = (
                "A new customer enquiry has been confirmed.\n\n"
                f"Lead ID: {lead.id}\n"
                f"Customer: {customer.full_name}\n"
                f"Customer email: {customer.email}\n"
                f"Enquiry type: {lead.enquiry_type}\n"
                f"Status: {lead.status}\n\n"
                "Please review the lead in the admin panel."
            )

        elif event_type == "lead_status_customer":
            previous_status = payload.get("previous_status")
            new_status = payload.get("new_status")

            if not previous_status or not new_status:
                raise ValueError("Missing lead status information")

            subject = "Clinic enquiry status updated"

            body = (
                f"Hello {customer.full_name},\n\n"
                "There is an update to your clinic enquiry.\n\n"
                f"Enquiry reference: {lead.id}\n"
                f"Previous status: {previous_status}\n"
                f"New status: {new_status}\n\n"
                "Please contact the clinic if you need further information."
            )

        else:
            raise ValueError("Unsupported email outbox event type")

    return subject, body


async def _mark_email_sent(
    email_id: int,
    claimed_locked_until: datetime,
) -> None:
    """Mark an email sent only if this worker still owns its claim."""

    async with AsyncSessionLocal() as db:
        row = await db.scalar(
            select(EmailOutbox)
            .where(
                EmailOutbox.id == email_id,
                EmailOutbox.status == "processing",
                EmailOutbox.locked_until == claimed_locked_until,
            )
            .with_for_update()
        )

        if row is None:
            logger.warning(
                "Email claim lost before sent update: email_id=%s",
                email_id,
            )
            return

        row.status = "sent"
        row.sent_at = datetime.now(timezone.utc)
        row.locked_until = None
        row.last_error = None

        await db.commit()


async def _mark_email_failed(
    email_id: int,
    claimed_locked_until: datetime,
    error: Exception,
) -> None:
    """Schedule a bounded retry or permanently fail an email."""

    async with AsyncSessionLocal() as db:
        row = await db.scalar(
            select(EmailOutbox)
            .where(
                EmailOutbox.id == email_id,
                EmailOutbox.status == "processing",
                EmailOutbox.locked_until == claimed_locked_until,
            )
            .with_for_update()
        )

        if row is None:
            logger.warning(
                "Email claim lost before failure update: email_id=%s",
                email_id,
            )
            return

        row.retry_count += 1
        row.locked_until = None

        # Store only a safe error description, not message contents or tokens.
        row.last_error = (f"{type(error).__name__}: email delivery failed")[:500]

        if row.retry_count >= MAX_RETRIES:
            row.status = "failed"

            logger.error(
                "Email permanently failed: email_id=%s retries=%s",
                email_id,
                row.retry_count,
            )

        else:
            delay = min(
                BASE_RETRY_DELAY_SECONDS * (2 ** (row.retry_count - 1)),
                MAX_RETRY_DELAY_SECONDS,
            )

            row.status = "pending"
            row.next_attempt_at = datetime.now(timezone.utc) + timedelta(seconds=delay)

            logger.warning(
                "Email delivery retry scheduled: email_id=%s "
                "retry=%s delay_seconds=%s error_type=%s",
                email_id,
                row.retry_count,
                delay,
                type(error).__name__,
            )

        await db.commit()


async def _process_email_batch() -> int:
    """Process a claimed batch of email events."""

    claimed = await _claim_pending_emails()
    processed = 0

    for item in claimed:
        email_id = item["id"]
        locked_until = item["locked_until"]

        try:
            subject, body = await _build_email_content(
                event_type=item["event_type"],
                payload=item["payload"],
            )

            # SMTP is intentionally called outside the database transaction.
            send_email_sync(
                to_email=item["recipient_email"],
                subject=subject,
                body=body,
            )

            await _mark_email_sent(
                email_id=email_id,
                claimed_locked_until=locked_until,
            )

            processed += 1

        except Exception as exc:
            await _mark_email_failed(
                email_id=email_id,
                claimed_locked_until=locked_until,
                error=exc,
            )

    return processed


async def _run_email_batch_and_dispose() -> int:
    """Run the batch and dispose database connections in the same loop."""

    try:
        return await _process_email_batch()

    finally:
        await engine.dispose()


@celery_app.task(
    name="app.tasks.email_outbox_tasks.process_email_outbox_task",
)
def process_email_outbox_task() -> int:
    """Celery entry point for transactional email delivery."""

    processed = asyncio.run(_run_email_batch_and_dispose())

    logger.info(
        "Email outbox batch completed: sent_count=%s",
        processed,
    )

    return processed

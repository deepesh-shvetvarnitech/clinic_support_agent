from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import EmailOutbox, Lead, User
from app.models.lead_status_history import LeadStatusHistory


async def enqueue_lead_confirmation_emails(
    db: AsyncSession,
    lead: Lead,
) -> int:
    """Add customer and per-admin confirmation emails to the DB transaction."""

    customer_email = await db.scalar(
        select(User.email).where(
            User.id == lead.user_id,
            User.is_active.is_(True),
        )
    )

    if not customer_email:
        raise ValueError(f"Active customer email not found for lead_id={lead.id}")

    events = [
        EmailOutbox(
            event_type="lead_confirmation_customer",
            recipient_email=customer_email,
            payload={
                "lead_id": lead.id,
                "recipient_type": "customer",
            },
            idempotency_key=f"lead:{lead.id}:confirmation:customer",
        )
    ]

    admin_result = await db.execute(
        select(User.id, User.email).where(
            User.role == "admin",
            User.is_active.is_(True),
        )
    )

    for admin_id, admin_email in admin_result.all():
        events.append(
            EmailOutbox(
                event_type="lead_confirmation_admin",
                recipient_email=admin_email,
                payload={
                    "lead_id": lead.id,
                    "recipient_type": "admin",
                },
                idempotency_key=(f"lead:{lead.id}:confirmation:admin:{admin_id}"),
            )
        )

    db.add_all(events)
    return len(events)


async def enqueue_lead_status_email(
    db: AsyncSession,
    lead: Lead,
    history: LeadStatusHistory,
) -> None:
    """Add a lead status email to the current DB transaction."""

    customer_email = await db.scalar(
        select(User.email).where(
            User.id == lead.user_id,
            User.is_active.is_(True),
        )
    )

    if not customer_email:
        raise ValueError(f"Active customer email not found for lead_id={lead.id}")

    db.add(
        EmailOutbox(
            event_type="lead_status_customer",
            recipient_email=customer_email,
            payload={
                "lead_id": lead.id,
                "previous_status": history.previous_status,
                "new_status": history.new_status,
            },
            idempotency_key=f"lead:{lead.id}:status:{history.id}",
        )
    )

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Conversation,
    CustomerProfile,
    Lead,
    LeadEnquiryDraft,
)

DRAFT_EXPIRY_HOURS = 24


async def create_enquiry_draft(
    db: AsyncSession,
    user_id: int,
    conversation_id: int,
    enquiry_type: str,
    message: str,
) -> LeadEnquiryDraft:
    """Create a pending enquiry draft without creating a Lead."""

    conversation = await db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
    )

    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )

    profile = await db.scalar(
        select(CustomerProfile).where(CustomerProfile.user_id == user_id)
    )

    contact_phone = profile.phone_number if profile is not None else None

    now = datetime.now(timezone.utc)

    draft = LeadEnquiryDraft(
        user_id=user_id,
        conversation_id=conversation_id,
        enquiry_type=enquiry_type.strip(),
        message=message.strip(),
        contact_phone=contact_phone,
        status="pending_confirmation",
        expires_at=now + timedelta(hours=DRAFT_EXPIRY_HOURS),
    )

    try:
        db.add(draft)
        await db.commit()
        await db.refresh(draft)
    except Exception:
        await db.rollback()
        raise

    return draft


async def confirm_enquiry_draft(
    db: AsyncSession,
    draft_id: int,
    user_id: int,
) -> Lead:
    """Create a Lead only after explicit customer confirmation."""

    try:
        draft = await db.scalar(
            select(LeadEnquiryDraft)
            .where(
                LeadEnquiryDraft.id == draft_id,
                LeadEnquiryDraft.user_id == user_id,
            )
            .with_for_update()
        )

        if draft is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Enquiry draft not found.",
            )

        # Repeated confirmation returns the existing Lead.
        if draft.status == "confirmed" and draft.lead_id is not None:
            existing_lead = await db.get(Lead, draft.lead_id)

            if existing_lead is not None:
                return existing_lead

            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Confirmed Lead record was not found.",
            )

        if draft.status != "pending_confirmation":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Draft cannot be confirmed. Current status: {draft.status}",
            )

        now = datetime.now(timezone.utc)

        if draft.expires_at <= now:
            draft.status = "expired"
            await db.commit()

            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="Enquiry draft has expired. Please create a new enquiry.",
            )

        lead = Lead(
            user_id=draft.user_id,
            conversation_id=draft.conversation_id,
            enquiry_type=draft.enquiry_type,
            message=draft.message,
            is_confirmed=True,
            confirmed_at=now,
            status="new",
        )

        db.add(lead)

        # Get the generated Lead ID before linking the draft.
        await db.flush()

        draft.lead_id = lead.id
        draft.status = "confirmed"

        await db.commit()
        await db.refresh(lead)

        return lead

    except HTTPException:
        raise
    except Exception:
        await db.rollback()
        raise

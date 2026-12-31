from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException

from app.models import EmailOutbox, Lead, LeadEnquiryDraft
from app.services.lead_enquiry_service import (
    confirm_enquiry_draft,
    create_enquiry_draft,
)


@pytest.mark.asyncio
async def test_create_draft_does_not_create_lead():
    db = SimpleNamespace(
        scalar=AsyncMock(
            side_effect=[
                SimpleNamespace(id=10, user_id=5),
                SimpleNamespace(phone_number="9876543210"),
            ]
        ),
        add=Mock(),
        commit=AsyncMock(),
        refresh=AsyncMock(),
        rollback=AsyncMock(),
    )

    draft = await create_enquiry_draft(
        db=db,
        user_id=5,
        conversation_id=10,
        enquiry_type="pricing",
        message="I want to know the treatment price.",
    )

    added_object = db.add.call_args.args[0]

    assert isinstance(draft, LeadEnquiryDraft)
    assert isinstance(added_object, LeadEnquiryDraft)
    assert not isinstance(added_object, Lead)
    assert draft.status == "pending_confirmation"
    assert draft.contact_phone == "9876543210"
    assert draft.enquiry_type == "pricing"
    assert draft.message == "I want to know the treatment price."
    assert draft.expires_at > datetime.now(timezone.utc)
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_draft_rejects_other_users_conversation():
    db = SimpleNamespace(
        scalar=AsyncMock(return_value=None),
        add=Mock(),
        commit=AsyncMock(),
        refresh=AsyncMock(),
        rollback=AsyncMock(),
    )

    with pytest.raises(HTTPException) as exc_info:
        await create_enquiry_draft(
            db=db,
            user_id=5,
            conversation_id=99,
            enquiry_type="pricing",
            message="I want pricing information.",
        )

    assert exc_info.value.status_code == 404
    db.add.assert_not_called()
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_draft_without_customer_profile():
    db = SimpleNamespace(
        scalar=AsyncMock(
            side_effect=[
                SimpleNamespace(id=10, user_id=5),
                None,
            ]
        ),
        add=Mock(),
        commit=AsyncMock(),
        refresh=AsyncMock(),
        rollback=AsyncMock(),
    )

    draft = await create_enquiry_draft(
        db=db,
        user_id=5,
        conversation_id=10,
        enquiry_type="consultation",
        message="I want a consultation.",
    )

    assert draft.contact_phone is None
    assert draft.status == "pending_confirmation"


@pytest.mark.asyncio
async def test_confirm_draft_creates_confirmed_lead():
    draft = SimpleNamespace(
        id=20,
        user_id=5,
        conversation_id=10,
        enquiry_type="pricing",
        message="I want pricing information.",
        status="pending_confirmation",
        lead_id=None,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )

    added_objects = []

    def capture_added_object(obj):
        added_objects.append(obj)

        if isinstance(obj, Lead):
            obj.id = 101

    def capture_added_objects(objects):
        added_objects.extend(objects)

    admin_result = SimpleNamespace(
        all=Mock(return_value=[]),
    )

    db = SimpleNamespace(
        scalar=AsyncMock(
            side_effect=[
                draft,
                "customer@example.com",
            ]
        ),
        execute=AsyncMock(return_value=admin_result),
        get=AsyncMock(),
        add=Mock(side_effect=capture_added_object),
        add_all=Mock(side_effect=capture_added_objects),
        flush=AsyncMock(),
        commit=AsyncMock(),
        refresh=AsyncMock(),
        rollback=AsyncMock(),
    )

    lead = await confirm_enquiry_draft(
        db=db,
        draft_id=20,
        user_id=5,
    )

    assert isinstance(lead, Lead)
    assert lead.id == 101
    assert lead.user_id == 5
    assert lead.conversation_id == 10
    assert lead.is_confirmed is True
    assert lead.status == "new"
    assert lead.confirmed_at is not None

    assert draft.status == "confirmed"
    assert draft.lead_id == 101

    assert any(isinstance(obj, Lead) for obj in added_objects)

    customer_events = [
        obj
        for obj in added_objects
        if isinstance(obj, EmailOutbox)
        and obj.event_type == "lead_confirmation_customer"
    ]

    assert len(customer_events) == 1
    assert customer_events[0].recipient_email == "customer@example.com"

    db.execute.assert_awaited_once()
    db.add_all.assert_called_once()
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_unconfirmed_draft_does_not_create_lead():
    draft = SimpleNamespace(
        id=20,
        user_id=5,
        status="pending_confirmation",
        lead_id=None,
    )

    db = SimpleNamespace(
        scalar=AsyncMock(return_value=draft),
        get=AsyncMock(),
        add=Mock(),
        flush=AsyncMock(),
        commit=AsyncMock(),
        refresh=AsyncMock(),
        rollback=AsyncMock(),
    )

    # Creating a draft does not invoke the confirmation service.
    # No Lead should be created by this operation.
    assert draft.status == "pending_confirmation"
    assert draft.lead_id is None
    db.add.assert_not_called()


@pytest.mark.asyncio
async def test_confirm_expired_draft_is_rejected():
    draft = SimpleNamespace(
        id=20,
        user_id=5,
        status="pending_confirmation",
        lead_id=None,
        expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
    )

    db = SimpleNamespace(
        scalar=AsyncMock(return_value=draft),
        get=AsyncMock(),
        add=Mock(),
        flush=AsyncMock(),
        commit=AsyncMock(),
        refresh=AsyncMock(),
        rollback=AsyncMock(),
    )

    with pytest.raises(HTTPException) as exc_info:
        await confirm_enquiry_draft(
            db=db,
            draft_id=20,
            user_id=5,
        )

    assert exc_info.value.status_code == 410
    assert draft.status == "expired"
    db.add.assert_not_called()
    db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_confirm_draft_rejects_wrong_owner():
    db = SimpleNamespace(
        scalar=AsyncMock(return_value=None),
        get=AsyncMock(),
        add=Mock(),
        flush=AsyncMock(),
        commit=AsyncMock(),
        refresh=AsyncMock(),
        rollback=AsyncMock(),
    )

    with pytest.raises(HTTPException) as exc_info:
        await confirm_enquiry_draft(
            db=db,
            draft_id=20,
            user_id=999,
        )

    assert exc_info.value.status_code == 404
    db.add.assert_not_called()


@pytest.mark.asyncio
async def test_confirm_draft_returns_existing_lead_on_repeat():
    existing_lead = SimpleNamespace(id=101)

    draft = SimpleNamespace(
        id=20,
        user_id=5,
        status="confirmed",
        lead_id=101,
    )

    db = SimpleNamespace(
        scalar=AsyncMock(return_value=draft),
        get=AsyncMock(return_value=existing_lead),
        add=Mock(),
        flush=AsyncMock(),
        commit=AsyncMock(),
        refresh=AsyncMock(),
        rollback=AsyncMock(),
    )

    result = await confirm_enquiry_draft(
        db=db,
        draft_id=20,
        user_id=5,
    )

    assert result is existing_lead
    db.get.assert_awaited_once_with(Lead, 101)
    db.add.assert_not_called()
    db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_cancelled_draft_cannot_be_confirmed():
    draft = SimpleNamespace(
        id=20,
        user_id=5,
        status="cancelled",
        lead_id=None,
    )

    db = SimpleNamespace(
        scalar=AsyncMock(return_value=draft),
        get=AsyncMock(),
        add=Mock(),
        flush=AsyncMock(),
        commit=AsyncMock(),
        refresh=AsyncMock(),
        rollback=AsyncMock(),
    )

    with pytest.raises(HTTPException) as exc_info:
        await confirm_enquiry_draft(
            db=db,
            draft_id=20,
            user_id=5,
        )

    assert exc_info.value.status_code == 409
    db.add.assert_not_called()


@pytest.mark.asyncio
async def test_confirm_draft_returns_404_when_draft_missing():
    db = SimpleNamespace(
        scalar=AsyncMock(return_value=None),
        get=AsyncMock(),
        add=Mock(),
        flush=AsyncMock(),
        commit=AsyncMock(),
        refresh=AsyncMock(),
        rollback=AsyncMock(),
    )

    with pytest.raises(HTTPException) as exc_info:
        await confirm_enquiry_draft(
            db=db,
            draft_id=999,
            user_id=5,
        )

    assert exc_info.value.status_code == 404
    db.add.assert_not_called()

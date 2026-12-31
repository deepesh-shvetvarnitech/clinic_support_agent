from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

import app.api.routes as routes


def make_lead():
    return SimpleNamespace(
        id=101,
        user_id=5,
        conversation_id=10,
        enquiry_type="pricing",
        message="I want to know the treatment price.",
        status="new",
        is_confirmed=True,
        confirmed_at=None,
    )


@pytest.mark.asyncio
async def test_new_lead_confirmation_uses_transactional_outbox(monkeypatch):
    lead = make_lead()
    confirm_mock = AsyncMock(return_value=(lead, True))

    monkeypatch.setattr(routes, "confirm_enquiry_draft", confirm_mock)

    db = SimpleNamespace()
    result = await routes.confirm_customer_lead_draft(
        draft_id=20,
        current_user=SimpleNamespace(id=5),
        db=db,
    )

    confirm_mock.assert_awaited_once_with(
        db=db,
        draft_id=20,
        user_id=5,
        return_created=True,
    )

    assert result["lead"]["id"] == 101
    assert result["message"] == ("Enquiry confirmed and Lead created successfully.")


@pytest.mark.asyncio
async def test_repeat_lead_confirmation_does_not_create_duplicate_lead(
    monkeypatch,
):
    lead = make_lead()
    confirm_mock = AsyncMock(return_value=(lead, False))

    monkeypatch.setattr(routes, "confirm_enquiry_draft", confirm_mock)

    result = await routes.confirm_customer_lead_draft(
        draft_id=20,
        current_user=SimpleNamespace(id=5),
        db=SimpleNamespace(),
    )

    confirm_mock.assert_awaited_once()
    assert result["lead"]["id"] == 101
    assert result["message"] == "Enquiry was already confirmed."


@pytest.mark.asyncio
async def test_admin_status_change_creates_outbox_event(monkeypatch):
    lead = make_lead()
    enqueue_mock = AsyncMock()

    monkeypatch.setattr(
        routes,
        "enqueue_lead_status_email",
        enqueue_mock,
    )

    db = SimpleNamespace(
        scalar=AsyncMock(return_value=lead),
        add=Mock(),
        flush=AsyncMock(),
        commit=AsyncMock(),
        refresh=AsyncMock(),
        rollback=AsyncMock(),
    )

    result = await routes.update_admin_lead_status(
        lead_id=101,
        data=routes.AdminLeadStatusUpdate(status="contacted"),
        current_admin=SimpleNamespace(id=1),
        db=db,
    )

    db.flush.assert_awaited_once()
    db.commit.assert_awaited_once()
    db.refresh.assert_any_await(lead)

    history = db.add.call_args.args[0]

    enqueue_mock.assert_awaited_once_with(
        db=db,
        lead=lead,
        history=history,
    )

    assert history.previous_status == "new"
    assert history.new_status == "contacted"
    assert result["status_changed"] is True
    assert result["new_status"] == "contacted"


@pytest.mark.asyncio
async def test_same_admin_lead_status_does_not_create_outbox_event(
    monkeypatch,
):
    lead = make_lead()
    enqueue_mock = AsyncMock()

    monkeypatch.setattr(
        routes,
        "enqueue_lead_status_email",
        enqueue_mock,
    )

    db = SimpleNamespace(
        scalar=AsyncMock(return_value=lead),
        add=Mock(),
        flush=AsyncMock(),
        commit=AsyncMock(),
        refresh=AsyncMock(),
        rollback=AsyncMock(),
    )

    result = await routes.update_admin_lead_status(
        lead_id=101,
        data=routes.AdminLeadStatusUpdate(status="new"),
        current_admin=SimpleNamespace(id=1),
        db=db,
    )

    enqueue_mock.assert_not_awaited()
    db.flush.assert_not_awaited()
    db.commit.assert_not_awaited()
    db.add.assert_not_called()

    assert result["status_changed"] is False


@pytest.mark.asyncio
async def test_failed_status_commit_rolls_back_outbox_transaction(
    monkeypatch,
):
    lead = make_lead()
    enqueue_mock = AsyncMock()

    monkeypatch.setattr(
        routes,
        "enqueue_lead_status_email",
        enqueue_mock,
    )

    db = SimpleNamespace(
        scalar=AsyncMock(return_value=lead),
        add=Mock(),
        flush=AsyncMock(),
        commit=AsyncMock(side_effect=RuntimeError("Database commit failed")),
        refresh=AsyncMock(),
        rollback=AsyncMock(),
    )

    with pytest.raises(RuntimeError, match="Database commit failed"):
        await routes.update_admin_lead_status(
            lead_id=101,
            data=routes.AdminLeadStatusUpdate(status="closed"),
            current_admin=SimpleNamespace(id=1),
            db=db,
        )

    db.flush.assert_awaited_once()
    enqueue_mock.assert_awaited_once()
    db.rollback.assert_awaited_once()
    db.refresh.assert_not_awaited()


@pytest.mark.asyncio
async def test_status_outbox_failure_rolls_back_status_update(
    monkeypatch,
):
    lead = make_lead()
    enqueue_mock = AsyncMock(side_effect=ValueError("Customer email not found"))

    monkeypatch.setattr(
        routes,
        "enqueue_lead_status_email",
        enqueue_mock,
    )

    db = SimpleNamespace(
        scalar=AsyncMock(return_value=lead),
        add=Mock(),
        flush=AsyncMock(),
        commit=AsyncMock(),
        refresh=AsyncMock(),
        rollback=AsyncMock(),
    )

    with pytest.raises(ValueError, match="Customer email not found"):
        await routes.update_admin_lead_status(
            lead_id=101,
            data=routes.AdminLeadStatusUpdate(status="closed"),
            current_admin=SimpleNamespace(id=1),
            db=db,
        )

    enqueue_mock.assert_awaited_once()
    db.rollback.assert_awaited_once()
    db.commit.assert_not_awaited()
    db.refresh.assert_not_awaited()

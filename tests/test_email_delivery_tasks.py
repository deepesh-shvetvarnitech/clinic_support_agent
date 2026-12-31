import smtplib
from unittest.mock import AsyncMock, Mock

import pytest

from app.tasks import email_tasks


@pytest.mark.parametrize(
    ("task", "expected_endpoint"),
    [
        (
            email_tasks.send_verification_email_task,
            "/api/v1/auth/verify-email",
        ),
        (
            email_tasks.send_password_reset_email_task,
            "/api/v1/auth/reset-password",
        ),
    ],
)
def test_token_email_success_deletes_token(
    monkeypatch,
    task,
    expected_endpoint,
):
    get_token_mock = AsyncMock(return_value="test-token-123")
    delete_token_mock = AsyncMock()
    send_email_mock = Mock()

    monkeypatch.setattr(
        email_tasks,
        "get_email_delivery_token",
        get_token_mock,
    )
    monkeypatch.setattr(
        email_tasks,
        "delete_email_delivery_token",
        delete_token_mock,
    )
    monkeypatch.setattr(
        email_tasks,
        "send_email_sync",
        send_email_mock,
    )

    result = task.run(
        to_email="customer@example.com",
        delivery_ref="test-delivery-ref",
    )

    assert "sent" in result.lower()

    get_token_mock.assert_awaited_once_with("test-delivery-ref")
    send_email_mock.assert_called_once()

    body = send_email_mock.call_args.args[2]

    assert expected_endpoint in body
    assert "test-token-123" in body
    assert "\n" in body
    assert "\\n" not in body

    delete_token_mock.assert_awaited_once_with("test-delivery-ref")


@pytest.mark.parametrize(
    "task",
    [
        email_tasks.send_verification_email_task,
        email_tasks.send_password_reset_email_task,
    ],
)
def test_token_email_failure_preserves_token(
    monkeypatch,
    task,
):
    get_token_mock = AsyncMock(return_value="test-token-123")
    delete_token_mock = AsyncMock()
    send_email_mock = Mock(side_effect=smtplib.SMTPException("Simulated SMTP failure"))

    monkeypatch.setattr(
        email_tasks,
        "get_email_delivery_token",
        get_token_mock,
    )
    monkeypatch.setattr(
        email_tasks,
        "delete_email_delivery_token",
        delete_token_mock,
    )
    monkeypatch.setattr(
        email_tasks,
        "send_email_sync",
        send_email_mock,
    )

    with pytest.raises(smtplib.SMTPException):
        task.run(
            to_email="customer@example.com",
            delivery_ref="test-delivery-ref",
        )

    get_token_mock.assert_awaited_once_with("test-delivery-ref")
    send_email_mock.assert_called_once()
    delete_token_mock.assert_not_awaited()


@pytest.mark.parametrize(
    "task",
    [
        email_tasks.send_verification_email_task,
        email_tasks.send_password_reset_email_task,
    ],
)
def test_token_email_missing_token_does_not_send_email(
    monkeypatch,
    task,
):
    get_token_mock = AsyncMock(return_value=None)
    delete_token_mock = AsyncMock()
    send_email_mock = Mock()

    monkeypatch.setattr(
        email_tasks,
        "get_email_delivery_token",
        get_token_mock,
    )
    monkeypatch.setattr(
        email_tasks,
        "delete_email_delivery_token",
        delete_token_mock,
    )
    monkeypatch.setattr(
        email_tasks,
        "send_email_sync",
        send_email_mock,
    )

    result = task.run(
        to_email="customer@example.com",
        delivery_ref="expired-delivery-ref",
    )

    assert "unavailable or expired" in result.lower()

    get_token_mock.assert_awaited_once_with("expired-delivery-ref")
    send_email_mock.assert_not_called()
    delete_token_mock.assert_not_awaited()

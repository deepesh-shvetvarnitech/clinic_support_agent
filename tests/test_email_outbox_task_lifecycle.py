import asyncio
from unittest.mock import AsyncMock

import pytest

from app.tasks import email_outbox_tasks


@pytest.mark.asyncio
async def test_email_batch_disposes_engine_in_same_event_loop(
    monkeypatch,
):
    captured_loops = []

    async def mock_process_email_batch():
        captured_loops.append(asyncio.get_running_loop())
        return 5

    async def mock_engine_dispose():
        captured_loops.append(asyncio.get_running_loop())

    monkeypatch.setattr(
        email_outbox_tasks,
        "_process_email_batch",
        mock_process_email_batch,
    )

    dispose_mock = AsyncMock(
        side_effect=mock_engine_dispose,
    )

    engine_class = type(email_outbox_tasks.engine)

    monkeypatch.setattr(
        engine_class,
        "dispose",
        dispose_mock,
    )

    result = await email_outbox_tasks._run_email_batch_and_dispose()

    assert result == 5
    assert len(captured_loops) == 2
    assert captured_loops[0] is captured_loops[1]
    dispose_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_email_batch_disposes_engine_when_batch_fails(
    monkeypatch,
):
    async def mock_process_email_batch():
        raise RuntimeError("Simulated email batch failure")

    monkeypatch.setattr(
        email_outbox_tasks,
        "_process_email_batch",
        mock_process_email_batch,
    )

    dispose_mock = AsyncMock()

    engine_class = type(email_outbox_tasks.engine)

    monkeypatch.setattr(
        engine_class,
        "dispose",
        dispose_mock,
    )

    with pytest.raises(
        RuntimeError,
        match="Simulated email batch failure",
    ):
        await email_outbox_tasks._run_email_batch_and_dispose()

    dispose_mock.assert_awaited_once()

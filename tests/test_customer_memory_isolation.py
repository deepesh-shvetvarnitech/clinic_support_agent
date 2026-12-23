from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services.customer_memory_service import (
    _parse_memory_response,
    delete_customer_memory,
    format_customer_memory_context,
    get_active_customer_memories,
)


@pytest.mark.asyncio
async def test_customer_a_memory_query_is_isolated():
    db = SimpleNamespace(
        execute=AsyncMock(
            return_value=SimpleNamespace(
                scalars=lambda: SimpleNamespace(all=lambda: [])
            )
        )
    )

    await get_active_customer_memories(db=db, user_id=101)

    db.execute.assert_awaited_once()

    statement = db.execute.call_args.args[0]
    compiled = statement.compile()

    assert "customer_memories.user_id" in str(statement)
    assert 101 in compiled.params.values()


@pytest.mark.asyncio
async def test_customer_b_memory_query_is_isolated():
    db = SimpleNamespace(
        execute=AsyncMock(
            return_value=SimpleNamespace(
                scalars=lambda: SimpleNamespace(all=lambda: [])
            )
        )
    )

    await get_active_customer_memories(db=db, user_id=202)

    statement = db.execute.call_args.args[0]
    compiled = statement.compile()

    assert "customer_memories.user_id" in str(statement)
    assert 202 in compiled.params.values()


@pytest.mark.asyncio
async def test_customer_cannot_delete_another_customer_memory():
    db = SimpleNamespace(
        execute=AsyncMock(
            return_value=SimpleNamespace(rowcount=0)
        ),
        flush=AsyncMock(),
    )

    deleted = await delete_customer_memory(
        db=db,
        user_id=202,
        memory_id=10,
    )

    statement = db.execute.call_args.args[0]
    compiled = statement.compile()

    assert deleted is False
    assert "customer_memories.user_id" in str(statement)
    assert 202 in compiled.params.values()
    assert 10 in compiled.params.values()
    db.flush.assert_awaited_once()


def test_sensitive_memory_is_not_included_in_ai_context():
    memories = [
        SimpleNamespace(
            category="language_preference",
            content="Prefers English",
        ),
        SimpleNamespace(
            category="general_preference",
            content="Has a medical diagnosis",
        ),
    ]

    context = format_customer_memory_context(memories)

    assert "Prefers English" in context
    assert "medical diagnosis" not in context


def test_invalid_memory_category_is_not_included():
    memories = [
        SimpleNamespace(
            category="password",
            content="Example secret",
        ),
    ]

    context = format_customer_memory_context(memories)

    assert context == ""


def test_sensitive_memory_extraction_is_rejected():
    response = (
        '{"memories": ['
        '{"category": "general_preference", '
        '"content": "My medical diagnosis is confidential"}'
        ']}'
    )

    assert _parse_memory_response(response) == []


@pytest.mark.asyncio
async def test_expired_memories_are_filtered_by_query():
    db = SimpleNamespace(
        execute=AsyncMock(
            return_value=SimpleNamespace(
                scalars=lambda: SimpleNamespace(all=lambda: [])
            )
        )
    )

    await get_active_customer_memories(db=db, user_id=101)

    statement = db.execute.call_args.args[0]

    assert "customer_memories.expires_at" in str(statement)
    assert "customer_memories.user_id" in str(statement)

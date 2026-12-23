
import asyncio
import logging

from app.core.celery_app import celery_app
from app.db.session import AsyncSessionLocal
from app.services.conversation_summary_service import (
    generate_conversation_summary,
)
from app.services.customer_memory_service import update_customer_memories

logger = logging.getLogger(__name__)


async def _process_conversation_context(
    conversation_id: int,
    user_id: int,
) -> dict:
    """Generate conversation summary and update customer memory."""

    result = {
        "conversation_id": conversation_id,
        "user_id": user_id,
        "summary_status": "pending",
        "memory_status": "pending",
        "memory_updated_count": 0,
    }

    # Generate and save conversation summary.
    async with AsyncSessionLocal() as db:
        try:
            summary = await generate_conversation_summary(
                db=db,
                conversation_id=conversation_id,
            )

            if summary:
                await db.commit()
                result["summary_status"] = "completed"
            else:
                await db.rollback()
                result["summary_status"] = "skipped"

        except Exception:
            await db.rollback()
            logger.exception(
                "Conversation summary failed. conversation_id=%s",
                conversation_id,
            )
            result["summary_status"] = "failed"

    # Extract and save customer-specific memories.
    async with AsyncSessionLocal() as db:
        try:
            updated_count = await update_customer_memories(
                db=db,
                user_id=user_id,
                conversation_id=conversation_id,
            )

            await db.commit()

            result["memory_updated_count"] = updated_count
            result["memory_status"] = (
                "completed" if updated_count else "skipped"
            )

        except Exception:
            await db.rollback()
            logger.exception(
                "Customer memory update failed. user_id=%s conversation_id=%s",
                user_id,
                conversation_id,
            )
            result["memory_status"] = "failed"

    if (
        result["summary_status"] == "failed"
        or result["memory_status"] == "failed"
    ):
        raise RuntimeError(
            "Conversation context processing was partially unsuccessful."
        )

    logger.info(
        "Conversation context processing completed. "
        "conversation_id=%s summary=%s memory=%s",
        conversation_id,
        result["summary_status"],
        result["memory_status"],
    )

    return result


@celery_app.task(
    name="app.tasks.conversation_tasks.process_conversation_context_task",
    bind=True,
    max_retries=2,
    default_retry_delay=30,
)
def process_conversation_context_task(
    self,
    conversation_id: int,
    user_id: int,
) -> dict:
    """Run summary and customer memory processing in Celery."""

    if not isinstance(conversation_id, int) or conversation_id <= 0:
        raise ValueError("Invalid conversation ID.")

    if not isinstance(user_id, int) or user_id <= 0:
        raise ValueError("Invalid customer user ID.")

    logger.info(
        "Conversation context task started. conversation_id=%s",
        conversation_id,
    )

    try:
        return asyncio.run(
            _process_conversation_context(
                conversation_id=conversation_id,
                user_id=user_id,
            )
        )

    except Exception as exc:
        logger.exception(
            "Conversation context task failed. conversation_id=%s",
            conversation_id,
        )

        raise self.retry(exc=exc) from exc

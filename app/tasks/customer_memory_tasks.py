import asyncio
import logging

from app.core.celery_app import celery_app
from app.db.session import AsyncSessionLocal
from app.services.customer_memory_service import (
    delete_expired_customer_memories,
)

logger = logging.getLogger(__name__)


async def _cleanup_expired_memories() -> int:
    """Delete all expired customer memory records."""

    async with AsyncSessionLocal() as db:
        try:
            deleted_count = await delete_expired_customer_memories(db)
            await db.commit()
            return deleted_count
        except Exception:
            await db.rollback()
            raise


@celery_app.task(
    name="app.tasks.customer_memory_tasks.cleanup_expired_memories_task",
    bind=True,
    max_retries=2,
    default_retry_delay=60,
)
def cleanup_expired_memories_task(self) -> dict:
    """Run expired customer memory cleanup."""

    try:
        deleted_count = asyncio.run(_cleanup_expired_memories())

        logger.info(
            "Customer memory retention task completed. deleted_count=%s",
            deleted_count,
        )

        return {
            "status": "completed",
            "deleted_count": deleted_count,
        }

    except Exception as exc:
        logger.exception("Customer memory retention task failed.")
        raise self.retry(exc=exc) from exc

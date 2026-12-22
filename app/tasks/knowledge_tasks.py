import asyncio
import logging

from app.core.celery_app import celery_app
from app.db.session import AsyncSessionLocal
from app.services.knowledge_ingestion_service import (
    ingest_knowledge_document,
)

logger = logging.getLogger(__name__)


async def _run_knowledge_ingestion(document_id: int) -> dict:
    """Run ingestion using the existing async database session."""

    async with AsyncSessionLocal() as db:
        result = await ingest_knowledge_document(
            db=db,
            document_id=document_id,
        )

        return {
            "document_id": result.document_id,
            "chunk_count": result.chunk_count,
            "character_count": result.character_count,
            "embedding_model": result.embedding_model,
            "embedding_dimensions": result.embedding_dimensions,
            "status": result.status,
            "fetched_at": (
                result.fetched_at.isoformat() if result.fetched_at else None
            ),
        }


@celery_app.task(
    name="app.tasks.knowledge_tasks.ingest_knowledge_document_task",
    bind=True,
    max_retries=2,
    default_retry_delay=30,
)
def ingest_knowledge_document_task(
    self,
    document_id: int,
) -> dict:
    """Execute document ingestion in a Celery worker."""

    if not isinstance(document_id, int) or document_id <= 0:
        raise ValueError("Invalid knowledge document ID.")

    logger.info(
        "Knowledge ingestion task started. document_id=%s",
        document_id,
    )

    try:
        result = asyncio.run(_run_knowledge_ingestion(document_id))

        logger.info(
            "Knowledge ingestion task completed. document_id=%s chunks=%s",
            document_id,
            result["chunk_count"],
        )

        return result

    except Exception as exc:
        logger.exception(
            "Knowledge ingestion task failed. document_id=%s",
            document_id,
        )

        raise self.retry(exc=exc) from exc

import math
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.knowledge_document import KnowledgeDocument
from app.schemas.knowledge import WebsiteSourceCreate


class KnowledgeDocumentStateError(Exception):
    """Raised when a knowledge document cannot perform the requested action."""


async def create_website_source(
    db: AsyncSession,
    source_data: WebsiteSourceCreate,
    uploaded_by_user_id: int,
) -> KnowledgeDocument:
    """Create one website knowledge source in pending status."""

    document = KnowledgeDocument(
        title=source_data.title,
        source_type="url",
        source_uri=str(source_data.url),
        content_text=None,
        status="pending",
        uploaded_by_user_id=uploaded_by_user_id,
    )

    db.add(document)

    try:
        await db.commit()
        await db.refresh(document)
    except Exception:
        await db.rollback()
        raise

    return document


async def create_bulk_website_sources(
    db: AsyncSession,
    sources: list[WebsiteSourceCreate],
    uploaded_by_user_id: int,
) -> list[KnowledgeDocument]:
    """Create multiple website knowledge sources in one transaction."""

    documents = [
        KnowledgeDocument(
            title=source.title,
            source_type="url",
            source_uri=str(source.url),
            content_text=None,
            status="pending",
            uploaded_by_user_id=uploaded_by_user_id,
        )
        for source in sources
    ]

    db.add_all(documents)

    try:
        await db.commit()

        for document in documents:
            await db.refresh(document)

    except Exception:
        await db.rollback()
        raise

    return documents


async def create_uploaded_file_source(
    db: AsyncSession,
    title: str,
    source_type: str,
    storage_key: str,
    uploaded_by_user_id: int,
) -> KnowledgeDocument:
    """Create a pending knowledge document for an uploaded file."""

    document = KnowledgeDocument(
        title=title,
        source_type=source_type,
        source_uri=None,
        file_storage_key=storage_key,
        content_text=None,
        status="pending",
        uploaded_by_user_id=uploaded_by_user_id,
    )

    db.add(document)

    try:
        await db.commit()
        await db.refresh(document)
    except Exception:
        await db.rollback()
        raise

    return document


async def list_knowledge_documents(
    db: AsyncSession,
    page: int = 1,
    page_size: int = 20,
    document_status: str | None = None,
) -> tuple[list[KnowledgeDocument], int]:
    """Return paginated knowledge documents and total count."""

    query = select(KnowledgeDocument)
    count_query = select(func.count()).select_from(KnowledgeDocument)

    if document_status is not None:
        query = query.where(KnowledgeDocument.status == document_status)
        count_query = count_query.where(KnowledgeDocument.status == document_status)

    total = await db.scalar(count_query)

    query = (
        query.order_by(KnowledgeDocument.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    result = await db.scalars(query)
    documents = list(result.all())

    return documents, total or 0


async def get_knowledge_document(
    db: AsyncSession,
    document_id: int,
) -> KnowledgeDocument | None:
    """Find a knowledge document by its ID."""

    return await db.get(KnowledgeDocument, document_id)


async def approve_knowledge_document(
    db: AsyncSession,
    document_id: int,
    admin_id: int,
) -> KnowledgeDocument | None:
    """Approve a document only when all its chunks have valid embeddings."""

    try:
        document_result = await db.execute(
            select(KnowledgeDocument)
            .where(KnowledgeDocument.id == document_id)
            .with_for_update()
        )
        document = document_result.scalar_one_or_none()

        if document is None:
            return None

        if document.status == "archived":
            raise KnowledgeDocumentStateError("Archived documents cannot be approved.")

        if document.status == "approved":
            raise KnowledgeDocumentStateError("Document is already approved.")

        chunk_result = await db.execute(
            select(KnowledgeChunk)
            .where(KnowledgeChunk.document_id == document_id)
            .order_by(KnowledgeChunk.chunk_index)
            .with_for_update()
        )
        chunks = list(chunk_result.scalars().all())

        if not chunks:
            raise KnowledgeDocumentStateError(
                "Document cannot be approved because no chunks are available. "
                "Run ingestion first."
            )

        expected_dimensions = settings.gemini_embedding_output_dimensionality
        expected_model = settings.gemini_embedding_model

        for chunk in chunks:
            if not chunk.content or not chunk.content.strip():
                raise KnowledgeDocumentStateError(
                    f"Chunk {chunk.id} has empty content and cannot be approved."
                )

            embedding = chunk.embedding

            if not isinstance(embedding, list):
                raise KnowledgeDocumentStateError(
                    f"Chunk {chunk.id} has no valid embedding."
                )

            if len(embedding) != expected_dimensions:
                raise KnowledgeDocumentStateError(
                    f"Chunk {chunk.id} has an invalid embedding dimension. "
                    f"Expected {expected_dimensions}, got {len(embedding)}."
                )

            if not all(
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(float(value))
                for value in embedding
            ):
                raise KnowledgeDocumentStateError(
                    f"Chunk {chunk.id} contains invalid embedding values."
                )

            if chunk.embedding_model != expected_model:
                raise KnowledgeDocumentStateError(
                    f"Chunk {chunk.id} uses an unexpected embedding model. "
                    "Reprocess the document with the configured embedding model."
                )

        now = datetime.now(timezone.utc)

        document.status = "approved"
        document.approved_by_user_id = admin_id
        document.approved_at = now

        for chunk in chunks:
            chunk.status = "approved"

        await db.commit()
        await db.refresh(document)

        return document

    except Exception:
        await db.rollback()
        raise


async def reject_knowledge_document(
    db: AsyncSession,
    document_id: int,
) -> KnowledgeDocument | None:
    """Reject a document and all its chunks in one transaction."""

    try:
        document_result = await db.execute(
            select(KnowledgeDocument)
            .where(KnowledgeDocument.id == document_id)
            .with_for_update()
        )
        document = document_result.scalar_one_or_none()

        if document is None:
            return None

        if document.status == "archived":
            raise KnowledgeDocumentStateError("Archived documents cannot be rejected.")

        if document.status == "rejected":
            raise KnowledgeDocumentStateError("Document is already rejected.")

        chunk_result = await db.execute(
            select(KnowledgeChunk)
            .where(KnowledgeChunk.document_id == document_id)
            .with_for_update()
        )
        chunks = list(chunk_result.scalars().all())

        document.status = "rejected"
        document.approved_by_user_id = None
        document.approved_at = None

        for chunk in chunks:
            chunk.status = "rejected"

        await db.commit()
        await db.refresh(document)

        return document

    except Exception:
        await db.rollback()
        raise


async def reprocess_knowledge_document(
    db: AsyncSession,
    document_id: int,
) -> KnowledgeDocument | None:
    """Reset a document and remove its old chunks for future processing."""

    document = await db.get(KnowledgeDocument, document_id)

    if document is None:
        return None

    if document.status == "archived":
        raise KnowledgeDocumentStateError("Archived documents cannot be reprocessed.")

    try:
        await db.execute(
            delete(KnowledgeChunk).where(KnowledgeChunk.document_id == document_id)
        )

        document.content_text = None
        document.status = "pending"
        document.approved_by_user_id = None
        document.approved_at = None

        await db.commit()
        await db.refresh(document)

    except Exception:
        await db.rollback()
        raise

    return document


async def delete_knowledge_document(
    db: AsyncSession,
    document_id: int,
) -> tuple[bool, str | None]:
    """Delete a document and return its existence and file storage key."""

    document = await db.get(KnowledgeDocument, document_id)

    if document is None:
        return False, None

    storage_key = document.file_storage_key

    try:
        await db.delete(document)
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    return True, storage_key

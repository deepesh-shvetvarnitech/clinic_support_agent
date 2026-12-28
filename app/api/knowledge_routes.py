import logging
from pathlib import Path
from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.dependencies import require_admin
from app.db.session import get_db
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.knowledge_document import KnowledgeDocument
from app.models.user import User
from app.providers.gemini_embedding_provider import GeminiEmbeddingProvider
from app.schemas.knowledge import (
    KnowledgeActionResponse,
    KnowledgeBulkCreateResponse,
    KnowledgeChunkListResponse,
    KnowledgeChunkPreviewItem,
    KnowledgeChunkPreviewRequest,
    KnowledgeChunkPreviewResponse,
    KnowledgeChunkResponse,
    KnowledgeDocumentListResponse,
    KnowledgeDocumentResponse,
    KnowledgeEmbeddingPreviewRequest,
    KnowledgeEmbeddingPreviewResponse,
    KnowledgeProcessingStatusResponse,
    KnowledgeRetrievalTestRequest,
    KnowledgeRetrievalTestResponse,
    KnowledgeRetrievedSourceResponse,
    KnowledgeStatus,
    WebsiteSourceBulkCreate,
    WebsiteSourceCreate,
)
from app.services.knowledge_chunking_service import (
    chunk_knowledge_sections,
)
from app.services.knowledge_file_storage import (
    KnowledgeFileStorageError,
    knowledge_file_storage,
)
from app.services.knowledge_file_validation import (
    MAX_KNOWLEDGE_FILE_SIZE,
    KnowledgeFileValidationError,
    validate_knowledge_file,
)
from app.services.knowledge_retrieval_service import (
    retrieve_knowledge,
    validate_embedding,
)
from app.services.knowledge_service import (
    KnowledgeDocumentStateError,
    approve_knowledge_document,
    create_bulk_website_sources,
    create_uploaded_file_source,
    create_website_source,
    delete_knowledge_document,
    get_knowledge_document,
    list_knowledge_documents,
    reject_knowledge_document,
    reprocess_knowledge_document,
)
from app.tasks.knowledge_tasks import ingest_knowledge_document_task

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/admin/knowledge",
    tags=["Knowledge Management"],
)

FILE_SOURCE_TYPES = {
    ".pdf": "pdf",
    ".csv": "csv",
    ".txt": "text",
    ".md": "markdown",
}


def queue_knowledge_ingestion(document_id: int) -> None:
    """Queue a knowledge document for background ingestion."""

    try:
        ingest_knowledge_document_task.delay(document_id)

        logger.info(
            "Knowledge ingestion queued. document_id=%s",
            document_id,
        )

    except Exception as exc:
        logger.exception(
            "Unable to queue knowledge ingestion. document_id=%s",
            document_id,
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Knowledge source was saved, but background ingestion "
                "could not be queued. Please retry later."
            ),
        ) from exc


# ==========================================================
# PART A - KNOWLEDGE SOURCE MANAGEMENT
# ==========================================================


@router.post(
    "/websites",
    response_model=KnowledgeDocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_website_source(
    source_data: WebsiteSourceCreate,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Add a website and queue background ingestion."""

    document = await create_website_source(
        db=db,
        source_data=source_data,
        uploaded_by_user_id=current_admin.id,
    )

    queue_knowledge_ingestion(document.id)

    logger.info(
        "Website source created and queued. admin_id=%s document_id=%s",
        current_admin.id,
        document.id,
    )

    return document


@router.post(
    "/websites/bulk",
    response_model=KnowledgeBulkCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_bulk_website_sources(
    source_data: WebsiteSourceBulkCreate,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Add multiple websites and queue their ingestion."""

    try:
        documents = await create_bulk_website_sources(
            db=db,
            sources=source_data.sources,
            uploaded_by_user_id=current_admin.id,
        )

        for document in documents:
            queue_knowledge_ingestion(document.id)

        logger.info(
            "Bulk website sources created and queued. "
            "admin_id=%s source_count=%s document_ids=%s",
            current_admin.id,
            len(documents),
            [document.id for document in documents],
        )

        return KnowledgeBulkCreateResponse(
            items=documents,
            total=len(documents),
            message="Website sources added and ingestion queued successfully.",
        )

    except HTTPException:
        raise

    except Exception as exc:
        logger.exception(
            "Bulk website source creation failed. admin_id=%s",
            current_admin.id,
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to create website sources.",
        ) from exc


@router.post(
    "/files",
    response_model=KnowledgeDocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_knowledge_file(
    file: UploadFile = File(...),
    title: str | None = Form(default=None, max_length=255),
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Upload and queue a PDF, CSV, TXT or Markdown document."""

    filename = file.filename

    if (
        not filename
        or "/" in filename
        or "\\" in filename
        or Path(filename).name != filename
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid filename.",
        )

    extension = Path(filename).suffix.lower()

    if extension not in FILE_SOURCE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF, CSV, TXT and Markdown files are allowed.",
        )

    document_title = title.strip() if title is not None else Path(filename).stem

    if not document_title:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Document title cannot be empty.",
        )

    if len(document_title) > 255:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Document title cannot exceed 255 characters.",
        )

    file_data = bytearray()

    try:
        while chunk := await file.read(1024 * 1024):
            file_data.extend(chunk)

            if len(file_data) > MAX_KNOWLEDGE_FILE_SIZE:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Knowledge file size must not exceed 10 MB.",
                )
    finally:
        await file.close()

    try:
        validate_knowledge_file(
            file_data=bytes(file_data),
            filename=filename,
        )
    except KnowledgeFileValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    source_type = FILE_SOURCE_TYPES[extension]

    try:
        storage_key = knowledge_file_storage.save(
            file_data=bytes(file_data),
            extension=extension,
        )
    except KnowledgeFileStorageError as exc:
        logger.exception(
            "Knowledge file storage failed. admin_id=%s",
            current_admin.id,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to store knowledge file.",
        ) from exc

    try:
        document = await create_uploaded_file_source(
            db=db,
            title=document_title,
            source_type=source_type,
            storage_key=storage_key,
            uploaded_by_user_id=current_admin.id,
        )
    except Exception:
        logger.exception(
            "Knowledge file database record creation failed. admin_id=%s",
            current_admin.id,
        )

        try:
            knowledge_file_storage.delete(storage_key)
        except KnowledgeFileStorageError:
            logger.exception("Failed to clean up uploaded file after database error.")

        raise

    try:
        queue_knowledge_ingestion(document.id)
    except HTTPException:
        logger.error(
            "Uploaded document remains pending because ingestion could "
            "not be queued. document_id=%s",
            document.id,
        )
        raise

    logger.info(
        "Knowledge file uploaded and queued. admin_id=%s document_id=%s "
        "source_type=%s file_size=%s",
        current_admin.id,
        document.id,
        source_type,
        len(file_data),
    )

    return document


@router.get(
    "",
    response_model=KnowledgeDocumentListResponse,
)
async def get_knowledge_sources(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    document_status: KnowledgeStatus | None = Query(
        default=None,
        alias="status",
    ),
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """List knowledge sources with pagination and status filtering."""

    documents, total = await list_knowledge_documents(
        db=db,
        page=page,
        page_size=page_size,
        document_status=document_status,
    )

    return KnowledgeDocumentListResponse(
        items=documents,
        total=total,
        page=page,
        page_size=page_size,
    )


# ==========================================================
# PART B - PROCESSING STATUS AND CHUNK INSPECTION
# ==========================================================


@router.get(
    "/{document_id}/status",
    response_model=KnowledgeProcessingStatusResponse,
)
async def get_knowledge_processing_status(
    document_id: int,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Read document processing and chunk statistics."""

    document = await db.get(KnowledgeDocument, document_id)

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Knowledge document not found.",
        )

    result = await db.execute(
        select(KnowledgeChunk).where(KnowledgeChunk.document_id == document_id)
    )
    chunks = result.scalars().all()

    pending_chunks = sum(chunk.status == "pending" for chunk in chunks)
    approved_chunks = sum(chunk.status == "approved" for chunk in chunks)
    rejected_chunks = sum(chunk.status == "rejected" for chunk in chunks)

    embedded_chunks = [
        chunk
        for chunk in chunks
        if isinstance(chunk.embedding, list) and len(chunk.embedding) > 0
    ]

    embedding_model = None
    embedding_dimensions = None

    if embedded_chunks:
        embedding_model = embedded_chunks[0].embedding_model
        embedding_dimensions = len(embedded_chunks[0].embedding)

    return KnowledgeProcessingStatusResponse(
        document_id=document.id,
        title=document.title,
        document_status=document.status,
        source_type=document.source_type,
        fetched_at=document.fetched_at,
        extracted_character_count=len(document.content_text or ""),
        total_chunks=len(chunks),
        pending_chunks=pending_chunks,
        approved_chunks=approved_chunks,
        rejected_chunks=rejected_chunks,
        embedded_chunks=len(embedded_chunks),
        embedding_model=embedding_model,
        embedding_dimensions=embedding_dimensions,
    )


@router.get(
    "/{document_id}/chunks",
    response_model=KnowledgeChunkListResponse,
)
async def get_knowledge_chunks(
    document_id: int,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    chunk_status: Literal[
        "pending",
        "approved",
        "rejected",
    ]
    | None = Query(default=None, alias="status"),
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """List document chunks without modifying them."""

    document = await db.get(KnowledgeDocument, document_id)

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Knowledge document not found.",
        )

    statement = select(KnowledgeChunk).where(KnowledgeChunk.document_id == document_id)

    if chunk_status is not None:
        statement = statement.where(KnowledgeChunk.status == chunk_status)

    count_result = await db.execute(
        select(KnowledgeChunk.id).where(KnowledgeChunk.document_id == document_id)
        if chunk_status is None
        else select(KnowledgeChunk.id).where(
            KnowledgeChunk.document_id == document_id,
            KnowledgeChunk.status == chunk_status,
        )
    )
    total = len(count_result.scalars().all())

    statement = (
        statement.order_by(KnowledgeChunk.chunk_index.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    result = await db.execute(statement)
    chunks = result.scalars().all()

    items = []

    for chunk in chunks:
        embedding_dimensions = (
            len(chunk.embedding) if isinstance(chunk.embedding, list) else 0
        )

        items.append(
            KnowledgeChunkResponse(
                id=chunk.id,
                document_id=chunk.document_id,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                language=chunk.language,
                status=chunk.status,
                embedding_model=chunk.embedding_model,
                embedding_dimensions=embedding_dimensions,
                source_page=chunk.source_page,
                character_count=len(chunk.content or ""),
                created_at=chunk.created_at,
            )
        )

    return KnowledgeChunkListResponse(
        document_id=document_id,
        total=total,
        page=page,
        page_size=page_size,
        items=items,
    )


# ==========================================================
# PART C - CHUNKING AND EMBEDDING PREVIEW
# ==========================================================


@router.post(
    "/chunk-preview",
    response_model=KnowledgeChunkPreviewResponse,
)
async def preview_knowledge_chunking(
    data: KnowledgeChunkPreviewRequest,
    current_admin: User = Depends(require_admin),
):
    """Preview chunking without saving anything to the database."""

    try:
        chunks = chunk_knowledge_sections(
            text=data.text,
            chunk_size=data.chunk_size,
            chunk_overlap=data.chunk_overlap,
        )
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    items = [
        KnowledgeChunkPreviewItem(
            chunk_index=chunk.chunk_index,
            content=chunk.content,
            language=chunk.language,
            source_page=chunk.source_page,
            character_count=chunk.character_count,
        )
        for chunk in chunks
    ]

    return KnowledgeChunkPreviewResponse(
        total_chunks=len(items),
        chunk_size=data.chunk_size,
        chunk_overlap=data.chunk_overlap,
        items=items,
    )


@router.post(
    "/embedding-preview",
    response_model=KnowledgeEmbeddingPreviewResponse,
)
async def preview_knowledge_embedding(
    data: KnowledgeEmbeddingPreviewRequest,
    current_admin: User = Depends(require_admin),
):
    """Generate a test embedding without saving it to the database."""

    try:
        provider = GeminiEmbeddingProvider()
        embedding = await provider.embed_document(data.text)

    except (ValueError, RuntimeError) as exc:
        logger.exception("Knowledge embedding preview failed.")

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to generate embedding with Gemini.",
        ) from exc

    expected_dimensions = settings.gemini_embedding_output_dimensionality

    is_valid = validate_embedding(
        embedding=embedding,
        expected_dimensions=expected_dimensions,
    )

    return KnowledgeEmbeddingPreviewResponse(
        embedding_model=settings.gemini_embedding_model,
        embedding_dimensions=len(embedding),
        valid=is_valid,
    )


# ==========================================================
# PART D - HYBRID RETRIEVAL TEST
# ==========================================================


@router.post(
    "/retrieval/test",
    response_model=KnowledgeRetrievalTestResponse,
)
async def test_knowledge_retrieval(
    data: KnowledgeRetrievalTestRequest,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Test hybrid retrieval against approved knowledge only."""

    try:
        result = await retrieve_knowledge(
            db=db,
            query=data.query,
            language=data.language,
            source_type=data.source_type,
            document_id=data.document_id,
        )

    except (ValueError, RuntimeError) as exc:
        logger.exception("Knowledge retrieval test failed.")

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Knowledge retrieval test could not be completed.",
        ) from exc

    sources = [
        KnowledgeRetrievedSourceResponse(
            document_id=source.document_id,
            document_title=source.document_title,
            source_type=source.source_type,
            chunk_id=source.chunk_id,
            chunk_index=source.chunk_index,
            similarity=source.similarity,
            source_page=source.source_page,
            semantic_rank=source.semantic_rank,
            keyword_rank=source.keyword_rank,
            rrf_score=source.rrf_score,
        )
        for source in result.sources
    ]

    logger.info(
        "Admin knowledge retrieval test completed. admin_id=%s source_count=%s",
        current_admin.id,
        len(sources),
    )

    return KnowledgeRetrievalTestResponse(
        query=data.query,
        total_sources=len(sources),
        context=result.context,
        sources=sources,
    )


# ==========================================================
# PART A - APPROVAL AND DOCUMENT ACTIONS
# ==========================================================


@router.post(
    "/{document_id}/approve",
    response_model=KnowledgeActionResponse,
)
async def approve_knowledge_source(
    document_id: int,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Approve a knowledge source."""

    try:
        document = await approve_knowledge_document(
            db=db,
            document_id=document_id,
            admin_id=current_admin.id,
        )
    except KnowledgeDocumentStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Knowledge document not found.",
        )

    logger.info(
        "Knowledge document approved. admin_id=%s document_id=%s",
        current_admin.id,
        document.id,
    )

    return KnowledgeActionResponse(
        message="Knowledge source approved successfully.",
        document_id=document.id,
        status=document.status,
    )


@router.post(
    "/{document_id}/reject",
    response_model=KnowledgeActionResponse,
)
async def reject_knowledge_source(
    document_id: int,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Reject a knowledge source."""

    try:
        document = await reject_knowledge_document(
            db=db,
            document_id=document_id,
        )
    except KnowledgeDocumentStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Knowledge document not found.",
        )

    logger.info(
        "Knowledge document rejected. admin_id=%s document_id=%s",
        current_admin.id,
        document.id,
    )

    return KnowledgeActionResponse(
        message="Knowledge source rejected successfully.",
        document_id=document.id,
        status=document.status,
    )


@router.post(
    "/{document_id}/reprocess",
    response_model=KnowledgeActionResponse,
)
async def reprocess_knowledge_source(
    document_id: int,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Reset and queue a knowledge source for ingestion."""

    try:
        document = await reprocess_knowledge_document(
            db=db,
            document_id=document_id,
        )
    except KnowledgeDocumentStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Knowledge document not found.",
        )

    queue_knowledge_ingestion(document.id)

    logger.info(
        "Knowledge document reset and queued. admin_id=%s document_id=%s",
        current_admin.id,
        document.id,
    )

    return KnowledgeActionResponse(
        message="Knowledge source reset and ingestion queued successfully.",
        document_id=document.id,
        status=document.status,
    )


@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_knowledge_source(
    document_id: int,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Delete a knowledge source and its stored file, if present."""

    deleted, storage_key = await delete_knowledge_document(
        db=db,
        document_id=document_id,
    )

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Knowledge document not found.",
        )

    if storage_key is not None:
        try:
            knowledge_file_storage.delete(storage_key)
        except KnowledgeFileStorageError:
            logger.exception(
                "Knowledge document file cleanup failed after database "
                "deletion. admin_id=%s document_id=%s",
                current_admin.id,
                document_id,
            )

    logger.info(
        "Knowledge document deleted. admin_id=%s document_id=%s",
        current_admin.id,
        document_id,
    )

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{document_id}",
    response_model=KnowledgeDocumentResponse,
)
async def get_knowledge_source(
    document_id: int,
    current_admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Get one knowledge source by ID."""

    document = await get_knowledge_document(
        db=db,
        document_id=document_id,
    )

    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Knowledge document not found.",
        )

    return document

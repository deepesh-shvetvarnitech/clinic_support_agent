
import logging
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.knowledge_document import KnowledgeDocument
from app.providers.gemini_embedding_provider import GeminiEmbeddingProvider
from app.services.knowledge_chunking_service import (
    chunk_knowledge_sections,
)
from app.services.knowledge_extraction_service import (
    extract_knowledge_file_text,
)
from app.services.knowledge_file_storage import knowledge_file_storage
from app.services.knowledge_website_extraction_service import (
    extract_website_text,
)

logger = logging.getLogger(__name__)


class KnowledgeIngestionError(Exception):
    """Raised when knowledge document ingestion fails."""


@dataclass(frozen=True)
class KnowledgeIngestionResult:
    document_id: int
    chunk_count: int
    character_count: int
    embedding_model: str
    embedding_dimensions: int
    status: str
    fetched_at: datetime | None = None


def normalize_knowledge_text(text: str) -> str:
    """Normalize extracted text without removing useful page markers."""

    if not isinstance(text, str):
        raise TypeError("Extracted knowledge content must be a string.")

    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\x00", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    normalized_lines = []

    for line in text.split("\n"):
        line = re.sub(r"[ \t]+", " ", line)
        normalized_lines.append(line.strip())

    normalized_text = "\n".join(normalized_lines)
    normalized_text = re.sub(r"\n{3,}", "\n\n", normalized_text)
    normalized_text = normalized_text.strip()

    if not normalized_text:
        raise KnowledgeIngestionError(
            "No readable text found after normalization."
        )

    maximum_characters = settings.knowledge_max_extracted_characters

    if len(normalized_text) > maximum_characters:
        raise KnowledgeIngestionError(
            "Extracted content exceeds the maximum allowed character limit."
        )

    return normalized_text


async def ingest_knowledge_document(
    db: AsyncSession,
    document_id: int,
) -> KnowledgeIngestionResult:
    """
    Extract, normalize, chunk and embed a knowledge document.

    Existing chunks are replaced only after all new embeddings
    have been generated successfully.
    """

    fetched_at = None

    try:
        document = await db.get(KnowledgeDocument, document_id)

        if document is None:
            raise KnowledgeIngestionError(
                f"Knowledge document {document_id} does not exist."
            )

        if document.status == "archived":
            raise KnowledgeIngestionError(
                "Archived knowledge documents cannot be ingested."
            )

        # 1. Extract original content.
        if document.source_type == "url":
            if not document.source_uri:
                raise KnowledgeIngestionError(
                    "Website source URL is missing."
                )

            website_result = await extract_website_text(
                document.source_uri
            )

            extracted_text = website_result.content_text
            fetched_at = website_result.fetched_at

        else:
            if not document.file_storage_key:
                raise KnowledgeIngestionError(
                    "Knowledge file storage reference is missing."
                )

            file_path = knowledge_file_storage.get_path(
                document.file_storage_key
            )

            extracted_text = extract_knowledge_file_text(
                file_path=file_path,
                source_type=document.source_type,
            )

        # 2. Normalize.
        normalized_text = normalize_knowledge_text(extracted_text)

        # 3. Advanced structured chunking.
        chunks = chunk_knowledge_sections(normalized_text)

        if not chunks:
            raise KnowledgeIngestionError(
                "No chunks were generated from the source."
            )

        # 4. Generate all embeddings before replacing old chunks.
        embedding_provider = GeminiEmbeddingProvider()

        prepared_chunks = []
        expected_dimensions = (
            settings.gemini_embedding_output_dimensionality
        )

        for chunk_data in chunks:
            embedding = await embedding_provider.embed_document(
                chunk_data.content
            )

            if len(embedding) != expected_dimensions:
                raise KnowledgeIngestionError(
                    "Generated embedding has an invalid dimension."
                )

            prepared_chunks.append(
                KnowledgeChunk(
                    document_id=document.id,
                    chunk_index=chunk_data.chunk_index,
                    content=chunk_data.content,
                    language=chunk_data.language,
                    status="pending",
                    embedding=embedding,
                    embedding_model=settings.gemini_embedding_model,
                    source_page=chunk_data.source_page,
                )
            )

        # 5. Replace old chunks only after successful embedding generation.
        await db.execute(
            delete(KnowledgeChunk).where(
                KnowledgeChunk.document_id == document.id
            )
        )

        document.content_text = normalized_text
        document.status = "pending"
        document.approved_by_user_id = None
        document.approved_at = None
        document.fetched_at = fetched_at

        db.add_all(prepared_chunks)

        await db.commit()

        logger.info(
            "Knowledge ingestion completed. document_id=%s chunks=%s",
            document.id,
            len(prepared_chunks),
        )

        return KnowledgeIngestionResult(
            document_id=document.id,
            chunk_count=len(prepared_chunks),
            character_count=len(normalized_text),
            embedding_model=settings.gemini_embedding_model,
            embedding_dimensions=expected_dimensions,
            status="pending",
            fetched_at=fetched_at,
        )

    except Exception as exc:
        await db.rollback()

        logger.exception(
            "Knowledge ingestion failed. document_id=%s",
            document_id,
        )

        if isinstance(exc, KnowledgeIngestionError):
            raise

        raise KnowledgeIngestionError(
            "Knowledge document ingestion failed."
        ) from exc

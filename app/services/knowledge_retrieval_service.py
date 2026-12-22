import logging
import math
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.knowledge_document import KnowledgeDocument
from app.providers.gemini_embedding_provider import GeminiEmbeddingProvider

logger = logging.getLogger(__name__)

RRF_CONSTANT = 60

SearchMode = Literal["keyword", "semantic", "hybrid"]


@dataclass(frozen=True)
class RetrievedSource:
    document_id: int
    document_title: str
    source_type: str
    chunk_id: int
    chunk_index: int
    similarity: float
    source_page: int | None
    semantic_rank: int | None = None
    keyword_rank: int | None = None
    rrf_score: float = 0.0


@dataclass(frozen=True)
class KnowledgeRetrievalResult:
    context: str
    sources: list[RetrievedSource]


@dataclass
class RankedChunk:
    chunk: object
    document_title: str
    source_type: str
    similarity: float = 0.0
    semantic_rank: int | None = None
    keyword_rank: int | None = None
    rrf_score: float = 0.0


def validate_embedding(
    embedding: list[float],
    expected_dimensions: int,
) -> bool:
    if not isinstance(embedding, list):
        return False

    if len(embedding) != expected_dimensions:
        return False

    return all(
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        for value in embedding
    )


def cosine_similarity(
    vector_a: list[float],
    vector_b: list[float],
) -> float:
    if len(vector_a) != len(vector_b):
        raise ValueError("Embedding dimensions do not match.")

    dot_product = math.fsum(
        float(a) * float(b) for a, b in zip(vector_a, vector_b, strict=True)
    )

    norm_a = math.sqrt(math.fsum(float(value) ** 2 for value in vector_a))

    norm_b = math.sqrt(math.fsum(float(value) ** 2 for value in vector_b))

    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0

    return dot_product / (norm_a * norm_b)


def build_base_statement(
    language: str | None = None,
    source_type: str | None = None,
    document_id: int | None = None,
):
    statement = (
        select(
            KnowledgeChunk,
            KnowledgeDocument.title,
            KnowledgeDocument.source_type,
        )
        .join(
            KnowledgeDocument,
            KnowledgeDocument.id == KnowledgeChunk.document_id,
        )
        .where(
            KnowledgeChunk.status == "approved",
            KnowledgeDocument.status == "approved",
        )
    )

    if language is not None:
        statement = statement.where(KnowledgeChunk.language == language)

    if source_type is not None:
        statement = statement.where(KnowledgeDocument.source_type == source_type)

    if document_id is not None:
        statement = statement.where(KnowledgeDocument.id == document_id)

    return statement


def add_rrf_score(
    ranked_chunks: dict[int, RankedChunk],
    chunk: object,
    document_title: str,
    source_type: str,
    rank: int,
    search_type: str,
) -> None:
    item = ranked_chunks.get(chunk.id)

    if item is None:
        item = RankedChunk(
            chunk=chunk,
            document_title=document_title,
            source_type=source_type,
        )
        ranked_chunks[chunk.id] = item

    item.rrf_score += 1.0 / (RRF_CONSTANT + rank)

    if search_type == "semantic":
        item.semantic_rank = rank

    elif search_type == "keyword":
        item.keyword_rank = rank


def build_retrieval_result(
    selected_chunks: list[RankedChunk],
) -> KnowledgeRetrievalResult:
    if not selected_chunks:
        return KnowledgeRetrievalResult(
            context="",
            sources=[],
        )

    context_parts = []
    sources = []

    for item in selected_chunks:
        chunk = item.chunk

        context_parts.append(
            f"[Document: {item.document_title}; "
            f"Document ID: {chunk.document_id}; "
            f"Chunk ID: {chunk.id}]\n"
            f"{chunk.content}"
        )

        sources.append(
            RetrievedSource(
                document_id=chunk.document_id,
                document_title=item.document_title,
                source_type=item.source_type,
                chunk_id=chunk.id,
                chunk_index=chunk.chunk_index,
                similarity=round(item.similarity, 6),
                source_page=chunk.source_page,
                semantic_rank=item.semantic_rank,
                keyword_rank=item.keyword_rank,
                rrf_score=round(item.rrf_score, 8),
            )
        )

    return KnowledgeRetrievalResult(
        context="\n\n".join(context_parts),
        sources=sources,
    )


async def search_knowledge(
    db: AsyncSession,
    query: str,
    search_mode: SearchMode = "hybrid",
    language: str | None = None,
    source_type: str | None = None,
    document_id: int | None = None,
) -> KnowledgeRetrievalResult:
    """Search approved knowledge using keyword, semantic or hybrid mode."""

    if not query or not query.strip():
        raise ValueError("Retrieval query cannot be empty.")

    if search_mode not in {"keyword", "semantic", "hybrid"}:
        raise ValueError("Invalid knowledge search mode.")

    query = query.strip()

    top_k = settings.rag_top_k
    threshold = settings.rag_similarity_threshold

    if top_k < 1:
        raise ValueError("RAG top_k must be greater than zero.")

    if not 0.0 <= threshold <= 1.0:
        raise ValueError("RAG similarity threshold must be between 0 and 1.")

    if document_id is not None and document_id < 1:
        raise ValueError("Document ID must be greater than zero.")

    ranked_chunks: dict[int, RankedChunk] = {}

    semantic_candidates_count = 0
    keyword_candidates_count = 0

    # ------------------------------------------------------
    # SEMANTIC SEARCH
    # ------------------------------------------------------

    if search_mode in {"semantic", "hybrid"}:
        expected_dimensions = settings.gemini_embedding_output_dimensionality
        expected_model = settings.gemini_embedding_model

        embedding_provider = GeminiEmbeddingProvider()

        query_embedding = await embedding_provider.embed_query(query)

        if not validate_embedding(
            query_embedding,
            expected_dimensions,
        ):
            raise ValueError("Query embedding has invalid dimensions or values.")

        semantic_statement = build_base_statement(
            language=language,
            source_type=source_type,
            document_id=document_id,
        ).where(KnowledgeChunk.embedding_model == expected_model)

        semantic_result = await db.execute(semantic_statement)

        semantic_candidates = []

        for chunk, title, current_source_type in semantic_result.all():
            if not chunk.content or not chunk.content.strip():
                continue

            if not validate_embedding(
                chunk.embedding,
                expected_dimensions,
            ):
                logger.warning(
                    "Skipping invalid knowledge embedding. Chunk ID=%s",
                    chunk.id,
                )
                continue

            similarity = cosine_similarity(
                query_embedding,
                chunk.embedding,
            )

            if similarity >= threshold:
                semantic_candidates.append(
                    (
                        similarity,
                        chunk,
                        title,
                        current_source_type,
                    )
                )

        semantic_candidates.sort(key=lambda item: (-item[0], item[1].id))

        semantic_candidates_count = len(semantic_candidates)

        for rank, (
            similarity,
            chunk,
            title,
            current_source_type,
        ) in enumerate(semantic_candidates, start=1):
            if search_mode == "semantic":
                ranked_chunks[chunk.id] = RankedChunk(
                    chunk=chunk,
                    document_title=title,
                    source_type=current_source_type,
                    similarity=similarity,
                    semantic_rank=rank,
                )

            else:
                add_rrf_score(
                    ranked_chunks=ranked_chunks,
                    chunk=chunk,
                    document_title=title,
                    source_type=current_source_type,
                    rank=rank,
                    search_type="semantic",
                )

                ranked_chunks[chunk.id].similarity = similarity

    # ------------------------------------------------------
    # KEYWORD SEARCH
    # ------------------------------------------------------

    if search_mode in {"keyword", "hybrid"}:
        keyword_vector = func.to_tsvector(
            "simple",
            KnowledgeChunk.content,
        )

        keyword_query = func.plainto_tsquery(
            "simple",
            query,
        )

        keyword_rank_expression = func.ts_rank_cd(
            keyword_vector,
            keyword_query,
        )

        keyword_statement = (
            build_base_statement(
                language=language,
                source_type=source_type,
                document_id=document_id,
            )
            .add_columns(keyword_rank_expression.label("keyword_rank"))
            .where(keyword_vector.op("@@")(keyword_query))
            .order_by(
                keyword_rank_expression.desc(),
                KnowledgeChunk.id.asc(),
            )
            .limit(max(top_k * 10, top_k))
        )

        keyword_result = await db.execute(keyword_statement)

        keyword_rows = keyword_result.all()
        keyword_candidates_count = len(keyword_rows)

        for rank, row in enumerate(keyword_rows, start=1):
            chunk, title, current_source_type, keyword_rank = row

            if not chunk.content or not chunk.content.strip():
                continue

            if search_mode == "keyword":
                ranked_chunks[chunk.id] = RankedChunk(
                    chunk=chunk,
                    document_title=title,
                    source_type=current_source_type,
                    keyword_rank=rank,
                )

            else:
                add_rrf_score(
                    ranked_chunks=ranked_chunks,
                    chunk=chunk,
                    document_title=title,
                    source_type=current_source_type,
                    rank=rank,
                    search_type="keyword",
                )

    # ------------------------------------------------------
    # FINAL RANKING
    # ------------------------------------------------------

    if search_mode == "semantic":
        selected_chunks = sorted(
            ranked_chunks.values(),
            key=lambda item: (
                -item.similarity,
                item.chunk.id,
            ),
        )[:top_k]

    elif search_mode == "keyword":
        selected_chunks = sorted(
            ranked_chunks.values(),
            key=lambda item: (
                item.keyword_rank or float("inf"),
                item.chunk.id,
            ),
        )[:top_k]

    else:
        selected_chunks = sorted(
            ranked_chunks.values(),
            key=lambda item: (
                -item.rrf_score,
                -item.similarity,
                item.chunk.id,
            ),
        )[:top_k]

    logger.info(
        "Knowledge search completed. Mode=%s Semantic=%s Keyword=%s Selected=%s",
        search_mode,
        semantic_candidates_count,
        keyword_candidates_count,
        len(selected_chunks),
    )

    return build_retrieval_result(selected_chunks)


async def retrieve_knowledge(
    db: AsyncSession,
    query: str,
    language: str | None = None,
    source_type: str | None = None,
    document_id: int | None = None,
) -> KnowledgeRetrievalResult:
    """Backward-compatible hybrid retrieval function."""

    return await search_knowledge(
        db=db,
        query=query,
        search_mode="hybrid",
        language=language,
        source_type=source_type,
        document_id=document_id,
    )

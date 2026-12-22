from types import SimpleNamespace

import pytest

from app.services import knowledge_retrieval_service as retrieval


class FakeEmbeddingProvider:
    async def embed_query(self, query):
        assert query == "clinic opening hours"
        return [1.0, 0.0]


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class FakeDB:
    def __init__(self, semantic_rows, keyword_rows=None):
        self.semantic_rows = semantic_rows
        self.keyword_rows = keyword_rows or []
        self.statements = []
        self.call_count = 0

    async def execute(self, statement):
        self.statements.append(statement)

        if self.call_count == 0:
            rows = self.semantic_rows
        else:
            rows = self.keyword_rows

        self.call_count += 1
        return FakeResult(rows)


def make_row(
    chunk_id,
    embedding,
    similarity_content="Sample clinic information",
):
    chunk = SimpleNamespace(
        id=chunk_id,
        document_id=100 + chunk_id,
        chunk_index=0,
        content=similarity_content,
        embedding=embedding,
        embedding_model="test-model",
        source_page=None,
        language="en",
    )

    return chunk, "Clinic Guide", "markdown"


def make_keyword_row(
    chunk_id,
    embedding,
    keyword_rank=0.5,
    similarity_content="Sample clinic information",
):
    return (
        *make_row(
            chunk_id,
            embedding,
            similarity_content,
        ),
        keyword_rank,
    )


def configure_settings(monkeypatch, top_k=2, threshold=0.70):
    monkeypatch.setattr(
        retrieval.settings,
        "gemini_embedding_output_dimensionality",
        2,
    )
    monkeypatch.setattr(
        retrieval.settings,
        "gemini_embedding_model",
        "test-model",
    )
    monkeypatch.setattr(retrieval.settings, "rag_top_k", top_k)
    monkeypatch.setattr(
        retrieval.settings,
        "rag_similarity_threshold",
        threshold,
    )


def patch_embedding_provider(monkeypatch):
    monkeypatch.setattr(
        retrieval,
        "GeminiEmbeddingProvider",
        FakeEmbeddingProvider,
    )


def test_validate_embedding():
    assert retrieval.validate_embedding([1.0, 0.0], 2)
    assert not retrieval.validate_embedding([1.0], 2)
    assert not retrieval.validate_embedding([1.0, float("nan")], 2)
    assert not retrieval.validate_embedding([1.0, float("inf")], 2)
    assert not retrieval.validate_embedding([True, 0.0], 2)


def test_cosine_similarity():
    assert retrieval.cosine_similarity(
        [1.0, 0.0],
        [1.0, 0.0],
    ) == pytest.approx(1.0)

    assert retrieval.cosine_similarity(
        [1.0, 0.0],
        [0.0, 1.0],
    ) == pytest.approx(0.0)

    assert (
        retrieval.cosine_similarity(
            [0.0, 0.0],
            [1.0, 0.0],
        )
        == 0.0
    )

    with pytest.raises(ValueError):
        retrieval.cosine_similarity([1.0], [1.0, 0.0])


@pytest.mark.asyncio
async def test_retrieval_applies_threshold_and_top_k(monkeypatch):
    configure_settings(monkeypatch, top_k=2, threshold=0.70)
    patch_embedding_provider(monkeypatch)

    rows = [
        make_row(1, [1.0, 0.0]),
        make_row(2, [0.8, 0.6]),
        make_row(3, [0.0, 1.0]),
    ]

    db = FakeDB(rows)
    result = await retrieval.retrieve_knowledge(
        db,
        "clinic opening hours",
    )

    assert len(result.sources) == 2
    assert [source.chunk_id for source in result.sources] == [1, 2]
    assert result.sources[0].similarity == pytest.approx(1.0)
    assert "Sample clinic information" in result.context
    assert db.call_count == 2


@pytest.mark.asyncio
async def test_retrieval_query_filters_approved_records(monkeypatch):
    configure_settings(monkeypatch)
    patch_embedding_provider(monkeypatch)

    db = FakeDB([])
    await retrieval.retrieve_knowledge(
        db,
        "clinic opening hours",
    )

    assert len(db.statements) == 2

    for statement in db.statements:
        compiled_query = str(statement.compile())

        assert "knowledge_chunks.status" in compiled_query
        assert "knowledge_documents.status" in compiled_query

    semantic_query = str(db.statements[0].compile())
    keyword_query = str(db.statements[1].compile())

    assert "knowledge_chunks.embedding_model" in semantic_query
    assert "to_tsvector" in keyword_query
    assert "plainto_tsquery" in keyword_query


@pytest.mark.asyncio
async def test_metadata_filters_are_applied(monkeypatch):
    configure_settings(monkeypatch)
    patch_embedding_provider(monkeypatch)

    db = FakeDB([])

    await retrieval.retrieve_knowledge(
        db,
        "clinic opening hours",
        language="en",
        source_type="markdown",
        document_id=101,
    )

    assert len(db.statements) == 2

    for statement in db.statements:
        compiled_query = str(statement.compile())

        assert "knowledge_chunks.language" in compiled_query
        assert "knowledge_documents.source_type" in compiled_query
        assert "knowledge_documents.id" in compiled_query


@pytest.mark.asyncio
async def test_invalid_chunk_embedding_is_skipped(monkeypatch):
    configure_settings(monkeypatch)
    patch_embedding_provider(monkeypatch)

    rows = [
        make_row(1, [1.0]),
        make_row(2, [1.0, 0.0]),
    ]

    db = FakeDB(rows)
    result = await retrieval.retrieve_knowledge(
        db,
        "clinic opening hours",
    )

    assert len(result.sources) == 1
    assert result.sources[0].chunk_id == 2


@pytest.mark.asyncio
async def test_keyword_only_result_is_returned(monkeypatch):
    configure_settings(monkeypatch, threshold=0.90)
    patch_embedding_provider(monkeypatch)

    semantic_rows = [
        make_row(1, [0.0, 1.0]),
    ]

    keyword_rows = [
        make_keyword_row(
            1,
            [0.0, 1.0],
            keyword_rank=0.8,
        ),
    ]

    db = FakeDB(
        semantic_rows=semantic_rows,
        keyword_rows=keyword_rows,
    )

    result = await retrieval.retrieve_knowledge(
        db,
        "clinic opening hours",
    )

    assert len(result.sources) == 1
    assert result.sources[0].chunk_id == 1
    assert result.sources[0].similarity == 0.0
    assert result.sources[0].semantic_rank is None
    assert result.sources[0].keyword_rank == 1
    assert result.sources[0].rrf_score > 0


@pytest.mark.asyncio
async def test_hybrid_result_combines_both_rankings(monkeypatch):
    configure_settings(monkeypatch)
    patch_embedding_provider(monkeypatch)

    semantic_rows = [
        make_row(1, [1.0, 0.0]),
        make_row(2, [0.8, 0.6]),
    ]

    keyword_rows = [
        make_keyword_row(
            2,
            [0.8, 0.6],
            keyword_rank=0.9,
        ),
        make_keyword_row(
            1,
            [1.0, 0.0],
            keyword_rank=0.7,
        ),
    ]

    db = FakeDB(
        semantic_rows=semantic_rows,
        keyword_rows=keyword_rows,
    )

    result = await retrieval.retrieve_knowledge(
        db,
        "clinic opening hours",
    )

    assert len(result.sources) == 2

    source_by_id = {source.chunk_id: source for source in result.sources}

    assert source_by_id[1].semantic_rank == 1
    assert source_by_id[1].keyword_rank == 2

    assert source_by_id[2].semantic_rank == 2
    assert source_by_id[2].keyword_rank == 1

    assert all(source.rrf_score > 0 for source in result.sources)


@pytest.mark.asyncio
async def test_no_relevant_knowledge_returns_empty_result(monkeypatch):
    configure_settings(monkeypatch, threshold=0.90)
    patch_embedding_provider(monkeypatch)

    db = FakeDB(
        [
            make_row(1, [0.0, 1.0]),
        ]
    )

    result = await retrieval.retrieve_knowledge(
        db,
        "clinic opening hours",
    )

    assert result.context == ""
    assert result.sources == []


@pytest.mark.asyncio
async def test_invalid_document_id_is_rejected(monkeypatch):
    configure_settings(monkeypatch)
    patch_embedding_provider(monkeypatch)

    db = FakeDB([])

    with pytest.raises(
        ValueError,
        match="Document ID must be greater than zero",
    ):
        await retrieval.retrieve_knowledge(
            db,
            "clinic opening hours",
            document_id=0,
        )


@pytest.mark.asyncio
async def test_empty_query_is_rejected():
    db = FakeDB([])

    with pytest.raises(
        ValueError,
        match="Retrieval query cannot be empty",
    ):
        await retrieval.retrieve_knowledge(db, "   ")

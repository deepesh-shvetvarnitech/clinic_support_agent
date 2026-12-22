
import pytest

from app.services.knowledge_chunking_service import (
    chunk_knowledge_sections,
    chunk_knowledge_text,
)


def test_short_text_returns_single_chunk():
    result = chunk_knowledge_sections(
        "Clinic provides appointment services.",
        chunk_size=500,
        chunk_overlap=50,
    )

    assert len(result) == 1
    assert result[0].chunk_index == 0
    assert result[0].content == "Clinic provides appointment services."
    assert result[0].character_count == len(result[0].content)


def test_chunks_respect_maximum_size():
    text = ("Clinic appointment information. " * 100)

    result = chunk_knowledge_sections(
        text,
        chunk_size=500,
        chunk_overlap=50,
    )

    assert len(result) > 1
    assert all(len(chunk.content) <= 500 for chunk in result)


def test_chunk_indexes_are_sequential():
    text = "Clinic information. " * 100

    result = chunk_knowledge_sections(
        text,
        chunk_size=300,
        chunk_overlap=30,
    )

    assert [chunk.chunk_index for chunk in result] == list(
        range(len(result))
    )


def test_page_metadata_is_extracted():
    text = (
        "[Page 1]\n"
        "Clinic introduction and appointment information.\n\n"
        "[Page 2]\n"
        "Clinic opening hours and contact information."
    )

    result = chunk_knowledge_sections(
        text,
        chunk_size=500,
        chunk_overlap=30,
    )

    assert len(result) == 1
    assert result[0].source_page == 2


def test_language_metadata_is_populated():
    result = chunk_knowledge_sections(
        "The clinic provides medical appointments and patient support.",
        chunk_size=500,
        chunk_overlap=50,
    )

    assert result[0].language == "en"


def test_legacy_function_returns_strings():
    result = chunk_knowledge_text(
        "Clinic information. " * 30,
        chunk_size=200,
        chunk_overlap=20,
    )

    assert result
    assert all(isinstance(chunk, str) for chunk in result)


def test_empty_text_is_rejected():
    with pytest.raises(ValueError):
        chunk_knowledge_sections("   ")


def test_invalid_overlap_is_rejected():
    with pytest.raises(ValueError):
        chunk_knowledge_sections(
            "Clinic information.",
            chunk_size=100,
            chunk_overlap=100,
        )


def test_invalid_chunk_size_is_rejected():
    with pytest.raises(ValueError):
        chunk_knowledge_sections(
            "Clinic information.",
            chunk_size=3000,
            chunk_overlap=100,
        )


def test_wrong_input_type_is_rejected():
    with pytest.raises(TypeError):
        chunk_knowledge_sections(None)

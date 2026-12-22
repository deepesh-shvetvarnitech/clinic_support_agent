import re
from dataclasses import dataclass

from app.ai.language import detect_language
from app.core.config import settings

MAX_CHUNK_SIZE = 600
MAX_CHUNK_OVERLAP = 150

PAGE_MARKER_PATTERN = re.compile(r"\[Page\s+(\d+)\]", re.IGNORECASE)

SENTENCE_BOUNDARY_PATTERN = re.compile(r"""(?<=[.!?])["')\]]*\s+""")


@dataclass(frozen=True)
class KnowledgeTextChunk:
    """Structured knowledge chunk with retrieval metadata."""

    chunk_index: int
    content: str
    language: str
    source_page: int | None
    character_count: int


def _validate_chunk_settings(size: int, overlap: int) -> None:
    if size <= 0:
        raise ValueError("Chunk size must be greater than zero.")

    if size > MAX_CHUNK_SIZE:
        raise ValueError(f"Chunk size cannot exceed {MAX_CHUNK_SIZE} characters.")

    if overlap < 0:
        raise ValueError("Chunk overlap cannot be negative.")

    if overlap > MAX_CHUNK_OVERLAP:
        raise ValueError(f"Chunk overlap cannot exceed {MAX_CHUNK_OVERLAP} characters.")

    if overlap >= size:
        raise ValueError("Chunk overlap must be smaller than chunk size.")


def _find_preferred_boundary(
    text: str,
    start: int,
    end: int,
) -> int:
    """Prefer paragraph, sentence, line and then word boundaries."""

    minimum_boundary = start + int((end - start) * 0.70)

    paragraph = text.rfind("\n\n", minimum_boundary, end)
    sentence_matches = list(
        SENTENCE_BOUNDARY_PATTERN.finditer(
            text,
            minimum_boundary,
            end,
        )
    )
    sentence = sentence_matches[-1].end() if sentence_matches else -1

    line = text.rfind("\n", minimum_boundary, end)
    word = text.rfind(" ", minimum_boundary, end)

    candidates = [
        paragraph + 2 if paragraph >= 0 else -1,
        sentence,
        line + 1 if line >= 0 else -1,
        word + 1 if word >= 0 else -1,
    ]

    for boundary in candidates:
        if boundary > start:
            return boundary

    return end


def _get_source_page(content: str) -> int | None:
    matches = PAGE_MARKER_PATTERN.findall(content)

    if not matches:
        return None

    return int(matches[-1])


def chunk_knowledge_sections(
    text: str,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> list[KnowledgeTextChunk]:
    """Generate paragraph- and sentence-aware structured chunks."""

    if not isinstance(text, str):
        raise TypeError("Knowledge text must be a string.")

    if not text.strip():
        raise ValueError("Knowledge text cannot be empty.")

    size = chunk_size if chunk_size is not None else settings.knowledge_chunk_size

    overlap = (
        chunk_overlap if chunk_overlap is not None else settings.knowledge_chunk_overlap
    )

    _validate_chunk_settings(size, overlap)

    text = text.strip()

    raw_chunks: list[str] = []
    start = 0
    text_length = len(text)

    while start < text_length:
        end = min(start + size, text_length)

        if end < text_length:
            end = _find_preferred_boundary(text, start, end)

        content = text[start:end].strip()

        if content:
            raw_chunks.append(content)

        if end >= text_length:
            break

        next_start = max(start + 1, end - overlap)

        # Move to a nearby word boundary without losing forward progress.
        if next_start > start:
            whitespace = text.find(" ", next_start, min(next_start + 30, end))

            if whitespace != -1:
                next_start = whitespace + 1

        if next_start <= start:
            raise RuntimeError("Chunking failed to make forward progress.")

        start = next_start

    if not raw_chunks:
        raise RuntimeError("Chunking did not produce any chunks.")

    if any(len(chunk) > size for chunk in raw_chunks):
        raise RuntimeError("Generated chunk exceeds the configured size.")

    structured_chunks = []

    for index, content in enumerate(raw_chunks):
        structured_chunks.append(
            KnowledgeTextChunk(
                chunk_index=index,
                content=content,
                language=detect_language(content),
                source_page=_get_source_page(content),
                character_count=len(content),
            )
        )

    return structured_chunks


def chunk_knowledge_text(
    text: str,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> list[str]:
    """Backward-compatible text-only chunking interface."""

    return [
        chunk.content
        for chunk in chunk_knowledge_sections(
            text=text,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
    ]

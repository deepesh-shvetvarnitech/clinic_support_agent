import csv
import io
import logging
from pathlib import Path

import pymupdf

logger = logging.getLogger(__name__)


class KnowledgeExtractionError(Exception):
    """Raised when knowledge source text extraction fails."""


def extract_knowledge_file_text(
    file_path: Path,
    source_type: str,
) -> str:
    """Extract readable text from a supported knowledge file."""

    if not file_path.exists() or not file_path.is_file():
        raise KnowledgeExtractionError("Knowledge file does not exist.")

    try:
        if source_type == "pdf":
            extracted_text = _extract_pdf(file_path)

        elif source_type == "csv":
            extracted_text = _extract_csv(file_path)

        elif source_type in {"text", "markdown"}:
            extracted_text = _extract_text(file_path)

        else:
            raise KnowledgeExtractionError(
                f"Unsupported knowledge source type: {source_type}"
            )

        extracted_text = extracted_text.strip()

        if not extracted_text:
            raise KnowledgeExtractionError(
                "No readable text found in the knowledge file."
            )

        logger.info(
            "Knowledge file text extracted. source_type=%s characters=%s",
            source_type,
            len(extracted_text),
        )

        return extracted_text

    except KnowledgeExtractionError:
        raise

    except Exception as exc:
        logger.exception(
            "Knowledge file extraction failed. source_type=%s",
            source_type,
        )
        raise KnowledgeExtractionError(
            "Unable to extract text from the knowledge file."
        ) from exc


def _extract_pdf(file_path: Path) -> str:
    """Extract text from every PDF page."""

    page_texts = []

    with pymupdf.open(file_path) as document:
        for page_number, page in enumerate(document, start=1):
            page_text = page.get_text("text").strip()

            if page_text:
                page_texts.append(f"[Page {page_number}]\n{page_text}")

    return "\n\n".join(page_texts)


def _extract_csv(file_path: Path) -> str:
    """Convert CSV rows into readable text."""

    content = file_path.read_text(encoding="utf-8-sig")
    reader = csv.reader(io.StringIO(content))

    rows = [
        " | ".join(cell.strip() for cell in row)
        for row in reader
        if row and any(cell.strip() for cell in row)
    ]

    return "\n".join(rows)


def _extract_text(file_path: Path) -> str:
    """Extract UTF-8 text from TXT or Markdown files."""

    return file_path.read_text(encoding="utf-8-sig")

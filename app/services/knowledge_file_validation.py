import csv
import io
from pathlib import Path

import pymupdf

MAX_KNOWLEDGE_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

ALLOWED_KNOWLEDGE_FORMATS = {
    ".pdf": "application/pdf",
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".md": "text/markdown",
}


class KnowledgeFileValidationError(Exception):
    """Raised when a knowledge document is invalid."""


def validate_knowledge_file(
    file_data: bytes,
    filename: str,
) -> dict:
    """Validate uploaded PDF, CSV, TXT and Markdown documents."""

    if not file_data:
        raise KnowledgeFileValidationError("Knowledge file cannot be empty.")

    if len(file_data) > MAX_KNOWLEDGE_FILE_SIZE:
        raise KnowledgeFileValidationError("Knowledge file size must not exceed 10 MB.")

    if not filename or Path(filename).name != filename:
        raise KnowledgeFileValidationError("Invalid knowledge filename.")

    extension = Path(filename).suffix.lower()

    if extension not in ALLOWED_KNOWLEDGE_FORMATS:
        raise KnowledgeFileValidationError(
            "Only PDF, CSV, TXT and Markdown files are allowed."
        )

    if extension == ".pdf":
        validate_pdf(file_data)
    elif extension == ".csv":
        validate_csv(file_data)
    else:
        validate_text(file_data)

    return {
        "extension": extension,
        "content_type": ALLOWED_KNOWLEDGE_FORMATS[extension],
        "file_size": len(file_data),
    }


def validate_pdf(file_data: bytes) -> None:
    """Validate actual PDF structure and readable pages."""

    if not file_data.startswith(b"%PDF-"):
        raise KnowledgeFileValidationError("Uploaded file is not a valid PDF.")

    try:
        with pymupdf.open(
            stream=file_data,
            filetype="pdf",
        ) as document:
            if document.is_encrypted:
                raise KnowledgeFileValidationError(
                    "Password-protected PDFs are not supported."
                )

            if document.page_count == 0:
                raise KnowledgeFileValidationError(
                    "PDF must contain at least one page."
                )

            if document.page_count > 500:
                raise KnowledgeFileValidationError(
                    "PDF cannot contain more than 500 pages."
                )

            for page in document:
                page.get_text()

    except KnowledgeFileValidationError:
        raise
    except (
        pymupdf.FileDataError,
        RuntimeError,
        ValueError,
    ) as exc:
        raise KnowledgeFileValidationError(
            "Uploaded PDF is corrupted or invalid."
        ) from exc


def validate_csv(file_data: bytes) -> None:
    """Validate UTF-8 CSV structure and readable rows."""

    try:
        content = file_data.decode("utf-8-sig")
        reader = csv.reader(io.StringIO(content, newline=""))

        rows = 0
        expected_columns = None

        for row in reader:
            if not row or all(not cell.strip() for cell in row):
                continue

            if expected_columns is None:
                expected_columns = len(row)

            if len(row) != expected_columns:
                raise KnowledgeFileValidationError(
                    "CSV rows must have a consistent number of columns."
                )

            rows += 1

            if rows > 100_000:
                raise KnowledgeFileValidationError(
                    "CSV cannot contain more than 100,000 rows."
                )

        if rows == 0:
            raise KnowledgeFileValidationError(
                "CSV file must contain at least one non-empty row."
            )

    except UnicodeDecodeError as exc:
        raise KnowledgeFileValidationError("CSV must use UTF-8 encoding.") from exc
    except csv.Error as exc:
        raise KnowledgeFileValidationError("CSV file contains invalid data.") from exc


def validate_text(file_data: bytes) -> None:
    """Validate UTF-8 TXT and Markdown content."""

    try:
        content = file_data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise KnowledgeFileValidationError(
            "TXT and Markdown files must use UTF-8 encoding."
        ) from exc

    if not content.strip():
        raise KnowledgeFileValidationError("Text file cannot contain only whitespace.")

    if "\x00" in content:
        raise KnowledgeFileValidationError("Text file contains invalid binary data.")

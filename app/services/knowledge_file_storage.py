import uuid
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

KNOWLEDGE_STORAGE_ROOT = (
    PROJECT_ROOT / "private_uploads" / "knowledge_documents"
).resolve()

ALLOWED_KNOWLEDGE_EXTENSIONS = {
    ".pdf",
    ".csv",
    ".txt",
    ".md",
}


class KnowledgeFileStorageError(Exception):
    """Raised when a knowledge file storage operation fails."""


class KnowledgeFileStorage:
    """Private storage for uploaded knowledge documents."""

    def __init__(self) -> None:
        self.storage_root = KNOWLEDGE_STORAGE_ROOT
        self.storage_root.mkdir(parents=True, exist_ok=True)

    def save(self, file_data: bytes, extension: str) -> str:
        """Save a knowledge file using a random server-generated filename."""

        extension = extension.lower()

        if extension not in ALLOWED_KNOWLEDGE_EXTENSIONS:
            raise KnowledgeFileStorageError("Unsupported knowledge file extension.")

        if not file_data:
            raise KnowledgeFileStorageError("Cannot store an empty knowledge file.")

        storage_key = f"{uuid.uuid4().hex}{extension}"
        file_path = self._resolve_path(storage_key)

        try:
            file_path.write_bytes(file_data)
        except OSError as exc:
            raise KnowledgeFileStorageError("Unable to save knowledge file.") from exc

        return storage_key

    def get_path(self, storage_key: str) -> Path:
        """Return the safe path of an existing knowledge file."""

        file_path = self._resolve_path(storage_key)

        if not file_path.is_file():
            raise KnowledgeFileStorageError("Knowledge file not found.")

        return file_path

    def delete(self, storage_key: str) -> None:
        """Delete a knowledge file safely."""

        file_path = self._resolve_path(storage_key)

        try:
            file_path.unlink(missing_ok=True)
        except OSError as exc:
            raise KnowledgeFileStorageError("Unable to delete knowledge file.") from exc

    def _resolve_path(self, storage_key: str) -> Path:
        """Prevent arbitrary paths and path traversal."""

        if not isinstance(storage_key, str):
            raise KnowledgeFileStorageError("Invalid storage key.")

        candidate = Path(storage_key)

        if (
            candidate.name != storage_key
            or candidate.suffix.lower() not in ALLOWED_KNOWLEDGE_EXTENSIONS
            or len(candidate.stem) != 32
        ):
            raise KnowledgeFileStorageError("Invalid storage key.")

        try:
            int(candidate.stem, 16)
        except ValueError as exc:
            raise KnowledgeFileStorageError("Invalid storage key.") from exc

        file_path = (self.storage_root / storage_key).resolve()

        if not file_path.is_relative_to(self.storage_root):
            raise KnowledgeFileStorageError("Path traversal detected.")

        return file_path


knowledge_file_storage = KnowledgeFileStorage()

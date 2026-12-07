
import uuid
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]

STORAGE_ROOT = (
    PROJECT_ROOT / "private_uploads" / "profile_images"
).resolve()

ALLOWED_EXTENSIONS = {
    ".jpg",
    ".png",
    ".webp",
}


class FileStorageError(Exception):
    """Raised when a private file storage operation fails."""


class LocalFileStorage:
    """Private local file storage with safe server-generated filenames."""

    def __init__(self) -> None:
        self.storage_root = STORAGE_ROOT
        self.storage_root.mkdir(parents=True, exist_ok=True)

    def save(self, file_data: bytes, extension: str) -> str:
        """Save file data using a random server-generated filename."""

        if extension not in ALLOWED_EXTENSIONS:
            raise FileStorageError("Unsupported file extension.")

        if not file_data:
            raise FileStorageError("Cannot store an empty file.")

        storage_key = f"{uuid.uuid4().hex}{extension}"
        file_path = self._resolve_path(storage_key)

        try:
            file_path.write_bytes(file_data)
        except OSError as exc:
            raise FileStorageError("Unable to save uploaded file.") from exc

        return storage_key

    def get_path(self, storage_key: str) -> Path:
        """Return the safe path of an existing stored file."""

        file_path = self._resolve_path(storage_key)

        if not file_path.is_file():
            raise FileStorageError("Stored file not found.")

        return file_path

    def delete(self, storage_key: str) -> None:
        """Delete a stored file safely."""

        file_path = self._resolve_path(storage_key)

        try:
            file_path.unlink(missing_ok=True)
        except OSError as exc:
            raise FileStorageError("Unable to delete stored file.") from exc

    def _resolve_path(self, storage_key: str) -> Path:
        """Prevent arbitrary paths and path traversal."""

        if not isinstance(storage_key, str):
            raise FileStorageError("Invalid storage key.")

        candidate = Path(storage_key)

        if (
            candidate.name != storage_key
            or candidate.suffix not in ALLOWED_EXTENSIONS
            or len(candidate.stem) != 32
        ):
            raise FileStorageError("Invalid storage key.")

        try:
            int(candidate.stem, 16)
        except ValueError as exc:
            raise FileStorageError("Invalid storage key.") from exc

        file_path = (self.storage_root / storage_key).resolve()

        if not file_path.is_relative_to(self.storage_root):
            raise FileStorageError("Path traversal detected.")

        return file_path


file_storage = LocalFileStorage()

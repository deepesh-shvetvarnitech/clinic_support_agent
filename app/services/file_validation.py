
from io import BytesIO

from PIL import Image, UnidentifiedImageError


MAX_PROFILE_IMAGE_SIZE = 1 * 1024 * 1024  # 1 MB

ALLOWED_IMAGE_FORMATS = {
    "JPEG": {
        "extension": ".jpg",
        "content_type": "image/jpeg",
    },
    "PNG": {
        "extension": ".png",
        "content_type": "image/png",
    },
    "WEBP": {
        "extension": ".webp",
        "content_type": "image/webp",
    },
}

MAX_IMAGE_PIXELS = 20_000_000


class ImageValidationError(Exception):
    """Raised when an uploaded image is invalid."""


def validate_profile_image(file_data: bytes) -> dict:
    """Validate actual image content, format and size."""

    if not file_data:
        raise ImageValidationError("Image file cannot be empty.")

    if len(file_data) > MAX_PROFILE_IMAGE_SIZE:
        raise ImageValidationError(
            "Image size must not exceed 1 MB."
        )

    try:
        with Image.open(BytesIO(file_data)) as image:
            image_format = image.format

            if image_format not in ALLOWED_IMAGE_FORMATS:
                raise ImageValidationError(
                    "Only JPEG, PNG and WebP images are allowed."
                )

            if (
                image.width <= 0
                or image.height <= 0
                or image.width * image.height > MAX_IMAGE_PIXELS
            ):
                raise ImageValidationError(
                    "Image dimensions are invalid or too large."
                )

            image.verify()

        # Reopen and decode the image to check its actual content.
        with Image.open(BytesIO(file_data)) as image:
            image.load()

    except ImageValidationError:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
    ) as exc:
        raise ImageValidationError(
            "Uploaded file is not a valid image."
        ) from exc

    return {
        "extension": ALLOWED_IMAGE_FORMATS[image_format]["extension"],
        "content_type": ALLOWED_IMAGE_FORMATS[image_format]["content_type"],
        "file_size": len(file_data),
    }

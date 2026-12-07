
from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import require_customer
from app.db.session import get_db
from app.models import CustomerProfile, ProfileImage, User
from app.schemas.profile import (
    CustomerProfileResponse,
    CustomerProfileUpdate,
)
from app.services.file_storage import (
    FileStorageError,
    file_storage,
)
from app.services.file_validation import (
    ImageValidationError,
    MAX_PROFILE_IMAGE_SIZE,
    validate_profile_image,
)


router = APIRouter(
    prefix="/api/v1/profile",
    tags=["Customer Profile"],
)


@router.get(
    "/me",
    response_model=CustomerProfileResponse,
)
async def get_my_profile(
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve the authenticated customer's own profile."""

    profile = await db.scalar(
        select(CustomerProfile).where(
            CustomerProfile.user_id == current_user.id
        )
    )

    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profile not found. Please update your profile first.",
        )

    return profile


@router.put(
    "/me",
    response_model=CustomerProfileResponse,
)
async def update_my_profile(
    data: CustomerProfileUpdate,
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    """Create or update only the authenticated customer's profile."""

    profile = await db.scalar(
        select(CustomerProfile).where(
            CustomerProfile.user_id == current_user.id
        )
    )

    if profile is None:
        profile = CustomerProfile(user_id=current_user.id)
        db.add(profile)

    update_data = data.model_dump(exclude_unset=True)

    for field, value in update_data.items():
        setattr(profile, field, value)

    await db.commit()
    await db.refresh(profile)

    return profile


@router.post(
    "/me/image",
    status_code=status.HTTP_201_CREATED,
)
async def upload_profile_image(
    file: UploadFile = File(...),
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    """Upload or replace the authenticated customer's profile image."""

    file_data = bytearray()

    try:
        while True:
            remaining = MAX_PROFILE_IMAGE_SIZE + 1 - len(file_data)
            chunk = await file.read(min(64 * 1024, remaining))

            if not chunk:
                break

            file_data.extend(chunk)

            if len(file_data) > MAX_PROFILE_IMAGE_SIZE:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Profile image must not exceed 1 MB.",
                )

        try:
            image_info = validate_profile_image(bytes(file_data))
        except ImageValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        profile = await db.scalar(
            select(CustomerProfile).where(
                CustomerProfile.user_id == current_user.id
            )
        )

        if profile is None:
            profile = CustomerProfile(user_id=current_user.id)
            db.add(profile)
            await db.flush()

        existing_image = await db.scalar(
            select(ProfileImage).where(
                ProfileImage.profile_id == profile.id
            )
        )

        old_storage_key = (
            existing_image.storage_key
            if existing_image is not None
            else None
        )

        try:
            new_storage_key = file_storage.save(
                bytes(file_data),
                image_info["extension"],
            )
        except FileStorageError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Unable to store profile image.",
            ) from exc

        try:
            if existing_image is None:
                existing_image = ProfileImage(
                    profile_id=profile.id,
                    storage_key=new_storage_key,
                    content_type=image_info["content_type"],
                    file_size=image_info["file_size"],
                )
                db.add(existing_image)
            else:
                existing_image.storage_key = new_storage_key
                existing_image.content_type = image_info["content_type"]
                existing_image.file_size = image_info["file_size"]

            await db.commit()

        except Exception:
            await db.rollback()
            try:
                file_storage.delete(new_storage_key)
            except FileStorageError:
                pass
            raise

        if old_storage_key is not None:
            try:
                file_storage.delete(old_storage_key)
            except FileStorageError:
                pass

        return {
            "message": "Profile image uploaded successfully.",
            "content_type": image_info["content_type"],
            "file_size": image_info["file_size"],
        }

    finally:
        await file.close()


@router.get("/me/image")
async def get_my_profile_image(
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve only the authenticated customer's own image."""

    profile = await db.scalar(
        select(CustomerProfile).where(
            CustomerProfile.user_id == current_user.id
        )
    )

    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profile not found.",
        )

    image_record = await db.scalar(
        select(ProfileImage).where(
            ProfileImage.profile_id == profile.id
        )
    )

    if image_record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profile image not found.",
        )

    try:
        image_path = file_storage.get_path(image_record.storage_key)
    except FileStorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profile image file not found.",
        ) from exc

    return FileResponse(
        path=image_path,
        media_type=image_record.content_type,
        filename=f"profile-image{image_path.suffix}",
    )


@router.delete(
    "/me/image",
    status_code=status.HTTP_200_OK,
)
async def delete_my_profile_image(
    current_user: User = Depends(require_customer),
    db: AsyncSession = Depends(get_db),
):
    """Delete only the authenticated customer's own image."""

    profile = await db.scalar(
        select(CustomerProfile).where(
            CustomerProfile.user_id == current_user.id
        )
    )

    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profile not found.",
        )

    image_record = await db.scalar(
        select(ProfileImage).where(
            ProfileImage.profile_id == profile.id
        )
    )

    if image_record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Profile image not found.",
        )

    storage_key = image_record.storage_key

    await db.delete(image_record)
    await db.commit()

    try:
        file_storage.delete(storage_key)
    except FileStorageError:
        # Database record is deleted; orphaned file needs cleanup.
        pass

    return {
        "message": "Profile image deleted successfully."
    }

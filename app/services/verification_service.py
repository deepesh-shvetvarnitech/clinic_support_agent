from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.redis import redis_client
from app.core.security import create_verification_token, decode_token
from app.models import User
from app.services.email_delivery_service import store_email_delivery_token


async def create_email_verification(user: User) -> tuple[str, str]:
    """Create verification token and store it for secure email delivery."""

    token, token_id = create_verification_token(user.id)

    await redis_client.set(
        f"email_verification:{token_id}",
        str(user.id),
        ex=settings.verification_token_expire_minutes * 60,
    )

    delivery_ref = await store_email_delivery_token(
        token,
        settings.verification_token_expire_minutes * 60,
    )

    return token, delivery_ref


async def verify_email_token(
    token: str,
    db: AsyncSession,
) -> User:
    """Validate a one-time token and verify the user's email."""

    try:
        payload = decode_token(token, "email_verification")
        token_id = payload["jti"]
        user_id = int(payload["sub"])
    except (ValueError, TypeError, KeyError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification token",
        ) from None

    stored_user_id = await redis_client.getdel(
        f"email_verification:{token_id}"
    )

    if stored_user_id != str(user_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification token is invalid, expired, or already used",
        )

    user = await db.get(User, user_id)

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    if user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email is already verified",
        )

    user.is_verified = True

    try:
        await db.commit()
        await db.refresh(user)
    except Exception:
        await db.rollback()
        raise

    return user

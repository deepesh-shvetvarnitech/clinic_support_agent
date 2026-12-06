from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.redis import redis_client
from app.core.security import create_verification_token, decode_token
from app.models import User


async def create_email_verification(user: User) -> str:
    """Create and store a one-time email verification token."""

    token, token_id = create_verification_token(user.id)

    redis_key = f"email_verification:{token_id}"

    await redis_client.set(
        redis_key,
        str(user.id),
        ex=settings.verification_token_expire_minutes * 60,
    )

    return token


async def verify_email_token(
    token: str,
    db: AsyncSession,
) -> User:
    """Validate a one-time token and verify the user's email."""

    try:
        payload = decode_token(token, "email_verification")
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification token",
        ) from exc

    token_id = payload["jti"]
    user_id = int(payload["sub"])
    redis_key = f"email_verification:{token_id}"

    # Atomically retrieve and delete the one-time token.
    stored_user_id = await redis_client.getdel(redis_key)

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

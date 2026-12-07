
import json

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.redis import redis_client
from app.core.security import (
    create_password_reset_token,
    decode_token,
    hash_password,
)
from app.models import User
from app.tasks.email_tasks import send_password_reset_email_task


async def create_password_reset(user: User) -> str:
    """Create and store a password-reset token in Redis."""

    token, token_id = create_password_reset_token(user.id)

    redis_key = f"password_reset:{token_id}"

    await redis_client.set(
        redis_key,
        str(user.id),
        ex=settings.password_reset_token_expire_minutes * 60,
    )

    send_password_reset_email_task.delay(user.email, token)

    return token


async def revoke_all_user_sessions(user_id: int) -> None:
    """Revoke all active authentication sessions for a user."""

    sessions_key = f"auth:user_sessions:{user_id}"

    refresh_jtis = await redis_client.smembers(sessions_key)

    if not refresh_jtis:
        await redis_client.delete(sessions_key)
        return

    async with redis_client.pipeline(transaction=True) as pipeline:
        for refresh_jti in refresh_jtis:
            pipeline.get(f"auth:refresh:{refresh_jti}")

        stored_sessions = await pipeline.execute()

    async with redis_client.pipeline(transaction=True) as pipeline:
        for refresh_jti, stored_session in zip(
            refresh_jtis,
            stored_sessions,
            strict=True,
        ):
            pipeline.delete(f"auth:refresh:{refresh_jti}")

            if stored_session:
                try:
                    if isinstance(stored_session, bytes):
                        stored_session = stored_session.decode("utf-8")

                    session_data = json.loads(stored_session)
                    access_jti = session_data.get("access_jti")

                    if access_jti:
                        pipeline.delete(f"auth:access:{access_jti}")

                except (json.JSONDecodeError, TypeError, UnicodeDecodeError):
                    pass

        pipeline.delete(sessions_key)
        await pipeline.execute()


async def reset_user_password(
    token: str,
    new_password: str,
    db: AsyncSession,
) -> bool:
    """Validate a one-time reset token and update the password."""

    try:
        payload = decode_token(token, "password_reset")

        user_id = int(payload["sub"])
        token_id = payload["jti"]

    except (ValueError, TypeError, KeyError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token.",
        ) from None

    redis_key = f"password_reset:{token_id}"

    stored_user_id = await redis_client.getdel(redis_key)

    if isinstance(stored_user_id, bytes):
        stored_user_id = stored_user_id.decode("utf-8")

    if stored_user_id != str(user_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reset token is invalid, expired, or already used.",
        )

    user = await db.get(User, user_id)

    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unable to reset password for this account.",
        )

    user.password_hash = hash_password(new_password)

    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    await revoke_all_user_sessions(user_id)

    return True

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
    """Create a password-reset token and store it in Redis."""

    token, token_id = create_password_reset_token(user.id)

    redis_key = f"password_reset:{token_id}"

    await redis_client.set(
        redis_key,
        str(user.id),
        ex=settings.password_reset_token_expire_minutes * 60,
    )

    instructions = (
        "Open your API Swagger page: http://127.0.0.1:8000/docs\n"
        "Find POST /api/v1/auth/reset-password.\n"
        "Use this JSON request body:\n"
        f'{{"token": "{token}", '
        '"new_password": "YourNewSecurePassword123"}}'
    )

    send_password_reset_email_task.delay(user.email, token)

    return token


async def revoke_all_user_sessions(user_id: int) -> None:
   

    sessions_key = f"auth:user_sessions:{user_id}"

    refresh_jtis = await redis_client.smembers(sessions_key)

    if not refresh_jtis:
        await redis_client.delete(sessions_key)
        return

    async with redis_client.pipeline(transaction=True) as pipeline:
        for refresh_jti in refresh_jtis:
            refresh_key = f"auth:refresh:{refresh_jti}"
            pipeline.get(refresh_key)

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
                    import json

                    session_data = json.loads(stored_session)
                    access_jti = session_data.get("access_jti")

                    if access_jti:
                        pipeline.delete(f"auth:access:{access_jti}")

                except (ValueError, TypeError):
                    pass

        pipeline.delete(sessions_key)
        await pipeline.execute()


async def reset_user_password(
    token: str,
    new_password: str,
    db: AsyncSession,
) -> None:
    """Validate a one-time reset token and update the password."""

    try:
        payload = decode_token(token, "password_reset")
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token",
        ) from exc

    user_id = int(payload["sub"])
    token_id = payload["jti"]
    redis_key = f"password_reset:{token_id}"

    stored_user_id = await redis_client.getdel(redis_key)

    if stored_user_id != str(user_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reset token is invalid, expired, or already used",
        )

    user = await db.get(User, user_id)

    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unable to reset password for this account",
        )

    user.password_hash = hash_password(new_password)

    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    await revoke_all_user_sessions(user_id)

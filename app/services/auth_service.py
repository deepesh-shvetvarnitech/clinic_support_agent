import json

from app.core.config import settings
from app.core.redis import redis_client
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
)
from app.schemas.auth import TokenResponse


def _session_keys(
    user_id: int,
    refresh_jti: str,
    access_jti: str,
) -> tuple[str, str, str]:
    return (
        f"auth:user_sessions:{user_id}",
        f"auth:refresh:{refresh_jti}",
        f"auth:access:{access_jti}",
    )


async def create_auth_session(user_id: int) -> TokenResponse:
    """Create access and refresh tokens and store their session in Redis."""

    access_token, access_jti = create_access_token(user_id)
    refresh_token, refresh_jti = create_refresh_token(user_id)

    access_ttl = settings.access_token_expire_minutes * 60
    refresh_ttl = settings.refresh_token_expire_days * 86400

    session_data = json.dumps(
        {
            "user_id": user_id,
            "access_jti": access_jti,
        }
    )

    user_sessions_key, refresh_key, access_key = _session_keys(
        user_id,
        refresh_jti,
        access_jti,
    )

    async with redis_client.pipeline(transaction=True) as pipeline:
        pipeline.set(refresh_key, session_data, ex=refresh_ttl)
        pipeline.set(access_key, refresh_jti, ex=access_ttl)
        pipeline.sadd(user_sessions_key, refresh_jti)
        pipeline.expire(user_sessions_key, refresh_ttl)
        await pipeline.execute()

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
    )


async def rotate_auth_session(refresh_token: str) -> TokenResponse:
    """Consume an old refresh token and issue a new token pair."""

    try:
        payload = decode_token(refresh_token, "refresh")
    except (ValueError, TypeError) as exc:
        raise ValueError("Invalid or expired refresh token") from exc

    user_id = int(payload["sub"])
    old_refresh_jti = payload["jti"]

    old_refresh_key = f"auth:refresh:{old_refresh_jti}"

    stored_session = await redis_client.getdel(old_refresh_key)

    if stored_session is None:
        raise ValueError("Refresh token is expired, invalid, or already used")

    try:
        session_data = json.loads(stored_session)
    except (json.JSONDecodeError, TypeError) as exc:
        raise ValueError("Invalid refresh session") from exc

    if session_data.get("user_id") != user_id:
        raise ValueError("Refresh session user mismatch")

    old_access_jti = session_data.get("access_jti")

    if not old_access_jti:
        raise ValueError("Invalid refresh session")

    user_sessions_key = f"auth:user_sessions:{user_id}"
    old_access_key = f"auth:access:{old_access_jti}"

    async with redis_client.pipeline(transaction=True) as pipeline:
        pipeline.delete(old_access_key)
        pipeline.srem(user_sessions_key, old_refresh_jti)
        await pipeline.execute()

    return await create_auth_session(user_id)


async def revoke_auth_session(refresh_token: str) -> bool:
    """Revoke a refresh session and its associated access token."""

    try:
        payload = decode_token(refresh_token, "refresh")
    except (ValueError, TypeError):
        return False

    user_id = int(payload["sub"])
    refresh_jti = payload["jti"]
    refresh_key = f"auth:refresh:{refresh_jti}"

    stored_session = await redis_client.getdel(refresh_key)

    if stored_session is None:
        return False

    try:
        session_data = json.loads(stored_session)
    except (json.JSONDecodeError, TypeError):
        return False

    if session_data.get("user_id") != user_id:
        return False

    access_jti = session_data.get("access_jti")
    user_sessions_key = f"auth:user_sessions:{user_id}"

    async with redis_client.pipeline(transaction=True) as pipeline:
        if access_jti:
            pipeline.delete(f"auth:access:{access_jti}")

        pipeline.srem(user_sessions_key, refresh_jti)
        await pipeline.execute()

    return True


import json

from fastapi import Depends, HTTPException, status
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import redis_client
from app.core.security import decode_token
from app.db.session import get_db
from app.models import User


bearer_scheme = HTTPBearer(auto_error=False)


def unauthorized_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Validate access token, Redis session, and load user."""

    if credentials is None:
        raise unauthorized_error()

    try:
        payload = decode_token(
            credentials.credentials,
            "access",
        )

        user_id = int(payload["sub"])
        access_jti = payload["jti"]

    except (ValueError, TypeError, KeyError):
        raise unauthorized_error() from None

    access_key = f"auth:access:{access_jti}"
    refresh_jti = await redis_client.get(access_key)

    if refresh_jti is None:
        raise unauthorized_error()

    refresh_key = f"auth:refresh:{refresh_jti}"
    stored_session = await redis_client.get(refresh_key)

    if stored_session is None:
        raise unauthorized_error()

    try:
        session_data = json.loads(stored_session)
    except (json.JSONDecodeError, TypeError):
        raise unauthorized_error() from None

    if (
        session_data.get("user_id") != user_id
        or session_data.get("access_jti") != access_jti
    ):
        raise unauthorized_error()

    user = await db.get(User, user_id)

    if user is None:
        raise unauthorized_error()

    return user


async def get_current_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    """Allow only active accounts."""

    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is inactive",
        )

    return current_user


async def require_customer(
    current_user: User = Depends(get_current_active_user),
) -> User:
    """Allow only active, verified customer accounts."""

    if current_user.role != "customer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customer access required",
        )

    if not current_user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email first",
        )

    return current_user


async def require_admin(
    current_user: User = Depends(get_current_active_user),
) -> User:
    """Allow only active admin accounts."""

    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )

    return current_user


from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
from jwt.exceptions import InvalidTokenError
from pwdlib import PasswordHash

from app.core.config import settings

password_hasher = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """Hash a password using the recommended Argon2 configuration."""
    return password_hasher.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its stored hash."""
    return password_hasher.verify(plain_password, hashed_password)


def create_token(
    subject: str,
    token_type: str,
    expires_delta: timedelta,
) -> tuple[str, str]:
    """Create a signed JWT and return the token with its unique JTI."""

    now = datetime.now(UTC)
    token_id = str(uuid4())

    payload = {
        "sub": subject,
        "type": token_type,
        "jti": token_id,
        "iat": now,
        "exp": now + expires_delta,
    }

    encoded_token = jwt.encode(
        payload,
        settings.secret_key,
        algorithm=settings.jwt_algorithm,
    )

    return encoded_token, token_id


def create_access_token(user_id: int) -> tuple[str, str]:
    """Create a short-lived access token."""

    return create_token(
        subject=str(user_id),
        token_type="access",
        expires_delta=timedelta(
            minutes=settings.access_token_expire_minutes
        ),
    )


def create_refresh_token(user_id: int) -> tuple[str, str]:
    """Create a refresh token."""

    return create_token(
        subject=str(user_id),
        token_type="refresh",
        expires_delta=timedelta(
            days=settings.refresh_token_expire_days
        ),
    )


def create_verification_token(user_id: int) -> tuple[str, str]:
    """Create an email verification token."""

    return create_token(
        subject=str(user_id),
        token_type="email_verification",
        expires_delta=timedelta(
            minutes=settings.verification_token_expire_minutes
        ),
    )


def create_password_reset_token(user_id: int) -> tuple[str, str]:
    """Create a password reset token."""

    return create_token(
        subject=str(user_id),
        token_type="password_reset",
        expires_delta=timedelta(
            minutes=settings.password_reset_token_expire_minutes
        ),
    )


def decode_token(token: str, expected_type: str) -> dict:
    """Decode a JWT and validate its purpose and required claims."""

    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[settings.jwt_algorithm],
            options={
                "require": ["sub", "type", "jti", "iat", "exp"],
            },
        )

        if payload.get("type") != expected_type:
            raise ValueError("Invalid token type")

        if not payload.get("sub", "").isdigit():
            raise ValueError("Invalid token subject")

        return payload

    except InvalidTokenError as exc:
        raise ValueError("Invalid or expired token") from exc

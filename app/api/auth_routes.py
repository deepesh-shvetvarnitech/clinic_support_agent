from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import hash_password, verify_password
from app.db.session import get_db
from app.models import User
from app.schemas.auth import (
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    MessageResponse,
    RefreshTokenRequest,
    RegisterRequest,
    RegisterResponse,
    ResetPasswordRequest,
    TokenResponse,
    VerifyEmailRequest,
)
from app.services.auth_service import (
    create_auth_session,
    revoke_auth_session,
    rotate_auth_session,
)
from app.services.password_reset_service import (
    create_password_reset,
    reset_user_password,
)
from app.services.verification_service import (
    create_email_verification,
    verify_email_token,
)
from app.tasks.email_tasks import (
    send_password_reset_email_task,
    send_verification_email_task,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


class ResendVerificationRequest(BaseModel):
    email: EmailStr


# --------------------------------------------------
# 1. Customer Registration
# --------------------------------------------------


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register_customer(
    data: RegisterRequest,
    db: AsyncSession = Depends(get_db),
):
    email = str(data.email).lower().strip()

    existing_user = await db.scalar(select(User).where(User.email == email))

    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=email,
        password_hash=hash_password(data.password),
        full_name=data.full_name.strip(),
        role="customer",
        is_active=True,
        is_verified=False,
    )

    db.add(user)

    try:
        await db.commit()
        await db.refresh(user)

    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from None

    verification_token, delivery_ref = await create_email_verification(user)

    send_verification_email_task.delay(
        user.email,
        delivery_ref,
    )

    return RegisterResponse(
        message="Registration successful. Please verify your email.",
        user_id=user.id,
        verification_token=(
            verification_token
            if settings.environment.lower() == "development"
            else None
        ),
    )


# --------------------------------------------------
# 2. Resend Verification Email
# --------------------------------------------------


@router.post(
    "/resend-verification",
    response_model=MessageResponse,
)
async def resend_verification_email(
    data: ResendVerificationRequest,
    db: AsyncSession = Depends(get_db),
):
    email = str(data.email).lower().strip()

    user = await db.scalar(select(User).where(User.email == email))

    # Same response for unknown, inactive, or already verified users.
    if user and user.is_active and not user.is_verified:
        _, delivery_ref = await create_email_verification(user)

        send_verification_email_task.delay(
            user.email,
            delivery_ref,
        )

    return MessageResponse(
        message=(
            "If an eligible unverified account exists, "
            "a verification email has been sent."
        )
    )


# --------------------------------------------------
# 3. Email Verification
# --------------------------------------------------


@router.post(
    "/verify-email",
    response_model=MessageResponse,
)
async def verify_customer_email(
    data: VerifyEmailRequest,
    db: AsyncSession = Depends(get_db),
):
    user = await verify_email_token(data.token, db)

    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification token.",
        )

    return MessageResponse(message="Email verified successfully.")


# --------------------------------------------------
# 4. Customer Login
# --------------------------------------------------


@router.post(
    "/login",
    response_model=TokenResponse,
)
async def login_customer(
    data: LoginRequest,
    db: AsyncSession = Depends(get_db),
):
    email = str(data.email).lower().strip()

    user = await db.scalar(select(User).where(User.email == email))

    if not user or not verify_password(
        data.password,
        user.password_hash,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is inactive.",
        )

    if not user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Please verify your email before login.",
        )

    return await create_auth_session(user.id)


# --------------------------------------------------
# 5. Refresh Access Token
# --------------------------------------------------


@router.post(
    "/refresh",
    response_model=TokenResponse,
)
async def refresh_access_token(
    data: RefreshTokenRequest,
):
    token_pair = await rotate_auth_session(data.refresh_token)

    if not token_pair:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
        )

    return token_pair


# --------------------------------------------------
# 6. Customer Logout
# --------------------------------------------------


@router.post(
    "/logout",
    response_model=MessageResponse,
)
async def logout_customer(
    data: RefreshTokenRequest,
):
    revoked = await revoke_auth_session(data.refresh_token)

    if not revoked:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
        )

    return MessageResponse(message="Logged out successfully.")


# --------------------------------------------------
# 7. Forgot Password
# --------------------------------------------------


@router.post(
    "/forgot-password",
    response_model=ForgotPasswordResponse,
)
async def forgot_password(
    data: ForgotPasswordRequest,
    db: AsyncSession = Depends(get_db),
):
    email = str(data.email).lower().strip()

    user = await db.scalar(select(User).where(User.email == email))

    reset_token = None

    if user and user.is_active and user.is_verified:
        reset_token, delivery_ref = await create_password_reset(user)

        send_password_reset_email_task.delay(
            user.email,
            delivery_ref,
        )

    response = {
        "message": (
            "If an eligible account exists, password reset instructions have been sent."
        )
    }

    if settings.environment.lower() == "development" and reset_token:
        response["reset_token"] = reset_token

    return ForgotPasswordResponse(**response)


# --------------------------------------------------
# 8. Reset Password
# --------------------------------------------------


@router.post(
    "/reset-password",
    response_model=MessageResponse,
)
async def reset_password(
    data: ResetPasswordRequest,
    db: AsyncSession = Depends(get_db),
):
    success = await reset_user_password(
        data.token,
        data.new_password,
        db,
    )

    if not success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token.",
        )

    return MessageResponse(message="Password reset successfully. Please login again.")

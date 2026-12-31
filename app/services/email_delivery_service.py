from uuid import uuid4

from app.core.redis import redis_client


async def store_email_delivery_token(
    token: str,
    expires_in_seconds: int,
) -> str:
    """Store a temporary email token and return an opaque reference."""

    delivery_ref = str(uuid4())
    redis_key = f"email_delivery_token:{delivery_ref}"

    await redis_client.set(
        redis_key,
        token,
        ex=expires_in_seconds,
    )

    return delivery_ref


async def get_email_delivery_token(
    delivery_ref: str,
) -> str | None:
    """Retrieve a token without deleting it, allowing task retries."""

    if not delivery_ref:
        return None

    return await redis_client.get(
        f"email_delivery_token:{delivery_ref}"
    )


async def delete_email_delivery_token(
    delivery_ref: str,
) -> None:
    """Delete a delivery token after successful email delivery."""

    if delivery_ref:
        await redis_client.delete(
            f"email_delivery_token:{delivery_ref}"
        )

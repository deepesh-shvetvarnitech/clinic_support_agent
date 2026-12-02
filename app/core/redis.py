from redis.asyncio import Redis

from app.core.config import settings

redis_client = Redis.from_url(
    settings.redis_url,
    decode_responses=True,
)


async def check_redis_connection() -> bool:
    response = await redis_client.ping()
    return response is True


async def close_redis_connection() -> None:
    await redis_client.aclose()

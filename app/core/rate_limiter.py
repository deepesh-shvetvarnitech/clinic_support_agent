
from fastapi import HTTPException, Request, status
from redis.exceptions import RedisError

from app.core.redis import redis_client


RATE_LIMIT_SCRIPT = """
local current = redis.call('INCR', KEYS[1])

if current == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end

return current
"""


def rate_limit(
    max_requests: int,
    window_seconds: int,
    scope: str,
):
    """Limit requests per client IP using Redis."""

    async def limiter(request: Request) -> None:
        client_ip = (
            request.client.host
            if request.client
            else "unknown"
        )

        redis_key = f"rate_limit:{scope}:{client_ip}"

        try:
            request_count = await redis_client.eval(
                RATE_LIMIT_SCRIPT,
                1,
                redis_key,
                window_seconds,
            )

            if request_count > max_requests:
                remaining_time = await redis_client.ttl(redis_key)

                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many requests. Please try again later.",
                    headers={
                        "Retry-After": str(max(remaining_time, 1))
                    },
                )

        except RedisError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication service is temporarily unavailable.",
            ) from exc

    return limiter

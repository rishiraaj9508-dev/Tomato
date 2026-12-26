from functools import lru_cache
import redis

from app.core.config import get_settings


@lru_cache
def get_redis() -> redis.Redis:
    settings = get_settings()
    return redis.Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=2.0,
        socket_timeout=2.0,
    )


get_redis_client = get_redis


def key(*parts: str) -> str:
    prefix = get_settings().REDIS_PREFIX.strip(":")
    clean = [p.strip(":") for p in parts if p]
    return ":".join([prefix, *clean]) if prefix else ":".join(clean)

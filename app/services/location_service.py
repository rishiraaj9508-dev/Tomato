import json
import logging
from datetime import UTC, datetime
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.integrations.redis_client import get_redis, key

logger = logging.getLogger(__name__)


def _geo_key() -> str:
    return key("riders", "geo")


def _last_seen_key(rider_id: int) -> str:
    return key("riders", "last_seen", str(rider_id))


def _meta_key(rider_id: int) -> str:
    return key("riders", "meta", str(rider_id))


def update_rider_location(
    rider_id: int,
    lat: float,
    lng: float,
    timestamp: datetime | None = None,
    redis_client=None,
) -> dict:
    settings = get_settings()
    now = datetime.now(UTC)
    ping_ts = timestamp.astimezone(UTC) if timestamp is not None else now

    age_seconds = (now - ping_ts).total_seconds()
    if age_seconds > settings.RIDER_MAX_PING_AGE_SECONDS:
        raise AppError(422, "STALE_LOCATION", "Location timestamp is too old")
    if age_seconds < -30:
        raise AppError(422, "INVALID_TIMESTAMP", "Location timestamp is in the future")

    client = redis_client or get_redis()
    payload = {
        "rider_id": rider_id,
        "lat": lat,
        "lng": lng,
        "timestamp": ping_ts.isoformat(),
        "last_seen_epoch": int(now.timestamp()),
        "online": True,
    }

    try:
        pipe = client.pipeline()
        pipe.geoadd(_geo_key(), (lng, lat, str(rider_id)))
        pipe.set(_last_seen_key(rider_id), str(int(now.timestamp())), ex=settings.RIDER_STALE_SECONDS)
        pipe.set(_meta_key(rider_id), json.dumps(payload), ex=settings.RIDER_STALE_SECONDS)
        pipe.execute()
    except RedisError as exc:
        logger.error("Redis failure updating location for rider_id=%s: %s", rider_id, exc)
        raise AppError(503, "REDIS_UNAVAILABLE", "Location service temporarily unavailable") from exc

    return payload


def is_online(rider_id: int, redis_client=None) -> bool:
    client = redis_client or get_redis()
    try:
        return bool(client.exists(_last_seen_key(rider_id)))
    except RedisError as exc:
        logger.error("Redis failure checking online status for rider_id=%s: %s", rider_id, exc)
        return False


is_rider_online = is_online


def get_location(rider_id: int, redis_client=None) -> dict | None:
    client = redis_client or get_redis()
    try:
        raw = client.get(_meta_key(rider_id))
        if not raw:
            return None
        data = json.loads(raw)
        data["online"] = bool(client.exists(_last_seen_key(rider_id)))
        return data
    except RedisError as exc:
        logger.error("Redis failure reading location for rider_id=%s: %s", rider_id, exc)
        raise AppError(503, "REDIS_UNAVAILABLE", "Location service temporarily unavailable") from exc


get_rider_location = get_location


def nearby(
    lat: float,
    lng: float,
    radius_km: float | None = None,
    count: int = 20,
    redis_client=None,
) -> list[tuple[int, float]]:
    settings = get_settings()
    search_radius = radius_km if radius_km is not None else settings.DISPATCH_RADIUS_KM
    client = redis_client or get_redis()

    try:
        results = client.geosearch(
            _geo_key(),
            longitude=lng,
            latitude=lat,
            radius=search_radius,
            unit="km",
            withdist=True,
            sort="ASC",
            count=count,
        )
    except RedisError as exc:
        logger.error("Redis GEOSEARCH failure: %s", exc)
        return []

    online_candidates: list[tuple[int, float]] = []
    stale_ids: list[str] = []
    for member, dist_km in results:
        if client.exists(_last_seen_key(int(member))):
            online_candidates.append((int(member), float(dist_km)))
        else:
            stale_ids.append(str(member))

    if stale_ids:
        try:
            client.zrem(_geo_key(), *stale_ids)
        except RedisError:
            pass

    return online_candidates


find_nearest_online_riders = nearby


def cleanup_stale_riders(redis_client=None) -> int:
    client = redis_client or get_redis()
    try:
        geo_key = _geo_key()
        members = client.zrange(geo_key, 0, -1)
        stale = [m for m in members if not client.exists(_last_seen_key(int(m)))]
        if stale:
            client.zrem(geo_key, *stale)
        return len(stale)
    except RedisError as exc:
        logger.error("Redis failure during stale rider cleanup: %s", exc)
        return 0

from datetime import UTC, datetime, timedelta
import uuid
from unittest.mock import patch
from redis.exceptions import ConnectionError as RedisConnectionError

from app.integrations.redis_client import get_redis, key
from app.services import location_service
from app.services.auth_service import register_user


def _make_user(client, db_session, role: str) -> tuple[int, dict[str, str]]:
    email = f"{role}-{uuid.uuid4().hex}@example.com"
    user = register_user(db_session, email=email, password="Password123!", role=role)
    token = client.post(
        "/api/auth/login",
        json={"email": email, "password": "Password123!"},
    ).json()["access_token"]
    return user.id, {"Authorization": f"Bearer {token}"}


def test_valid_location_update_and_admin_access(client, db_session):
    rider_id, rider_headers = _make_user(client, db_session, "rider")
    _, admin_headers = _make_user(client, db_session, "admin")

    res = client.post(
        f"/api/riders/{rider_id}/location",
        json={"lat": 28.6139, "lng": 77.2090},
        headers=rider_headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["rider_id"] == rider_id
    assert body["lat"] == 28.6139
    assert body["lng"] == 77.2090
    assert body["online"] is True

    admin_get = client.get(f"/api/riders/{rider_id}/location", headers=admin_headers)
    assert admin_get.status_code == 200
    assert admin_get.json()["rider_id"] == rider_id


def test_invalid_coordinates_rejected(client, db_session):
    rider_id, rider_headers = _make_user(client, db_session, "rider")

    for bad in [
        {"lat": 91.0, "lng": 77.2},
        {"lat": -90.1, "lng": 77.2},
        {"lat": 28.6, "lng": 181.0},
        {"lat": 28.6, "lng": -180.5},
    ]:
        res = client.post(f"/api/riders/{rider_id}/location", json=bad, headers=rider_headers)
        assert res.status_code == 422


def test_unauthorized_location_updates(client, db_session):
    rider1_id, rider1_headers = _make_user(client, db_session, "rider")
    rider2_id, _ = _make_user(client, db_session, "rider")
    _, cust_headers = _make_user(client, db_session, "customer")

    # Missing JWT
    assert client.post(f"/api/riders/{rider1_id}/location", json={"lat": 28.6, "lng": 77.2}).status_code == 401
    # Customer role
    assert client.post(f"/api/riders/{rider1_id}/location", json={"lat": 28.6, "lng": 77.2}, headers=cust_headers).status_code == 403
    # Rider updating another rider
    assert client.post(f"/api/riders/{rider2_id}/location", json={"lat": 28.6, "lng": 77.2}, headers=rider1_headers).status_code == 403
    # Customer reading rider location
    assert client.get(f"/api/riders/{rider1_id}/location", headers=cust_headers).status_code == 403


def test_stale_timestamp_rejected(client, db_session):
    rider_id, rider_headers = _make_user(client, db_session, "rider")
    old_ts = (datetime.now(UTC) - timedelta(minutes=10)).isoformat()

    res = client.post(
        f"/api/riders/{rider_id}/location",
        json={"lat": 28.6139, "lng": 77.2090, "timestamp": old_ts},
        headers=rider_headers,
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "STALE_LOCATION"


def test_offline_detection_and_stale_cleanup(client, db_session):
    rider_id, rider_headers = _make_user(client, db_session, "rider")
    client.post(
        f"/api/riders/{rider_id}/location",
        json={"lat": 28.6139, "lng": 77.2090},
        headers=rider_headers,
    )
    assert location_service.is_rider_online(rider_id) is True

    # Simulate 60s TTL expiration of last_seen and meta keys
    redis_client = get_redis()
    redis_client.delete(
        key("riders", "last_seen", str(rider_id)),
        key("riders", "meta", str(rider_id)),
    )

    assert location_service.is_rider_online(rider_id) is False
    nearby = location_service.find_nearest_online_riders(28.6139, 77.2090, radius_km=10.0)
    assert all(rid != rider_id for rid, _ in nearby)
    assert client.get(f"/api/riders/{rider_id}/location", headers=rider_headers).status_code == 404


def test_redis_unavailable_behavior(client, db_session):
    rider_id, rider_headers = _make_user(client, db_session, "rider")

    with patch("app.services.location_service.get_redis") as mock_get_redis:
        mock_client = mock_get_redis.return_value
        mock_client.pipeline.side_effect = RedisConnectionError("Redis down")

        res = client.post(
            f"/api/riders/{rider_id}/location",
            json={"lat": 28.6139, "lng": 77.2090},
            headers=rider_headers,
        )
        assert res.status_code == 503
        assert res.json()["error"]["code"] == "REDIS_UNAVAILABLE"

from app.core.config import get_settings


def test_eval_actors_disabled_by_default(client):
    res = client.post("/api/eval/actors", json={"riders": 2, "restaurants": 1, "customers": 1})
    assert res.status_code == 404


def test_eval_actors_enabled_seeds_valid_actors_and_tokens(client, monkeypatch):
    monkeypatch.setenv("EVAL_MODE", "true")
    get_settings.cache_clear()
    try:
        res = client.post(
            "/api/eval/actors",
            json={
                "riders": 3,
                "restaurants": 2,
                "customers": 2,
                "near": {"lat": 28.6139, "lng": 77.2090},
                "rider_capacity": 2,
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert len(body["riders"]) == 3
        assert len(body["restaurants"]) == 2
        assert len(body["customers"]) == 2

        cust_token = body["customers"][0]["token"]
        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {cust_token}"})
        assert me.status_code == 200
        assert me.json()["role"] == "customer"
    finally:
        monkeypatch.delenv("EVAL_MODE", raising=False)
        get_settings.cache_clear()

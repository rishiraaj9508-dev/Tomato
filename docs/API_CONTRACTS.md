# API Contracts (M1 & M2)

All errors use:
```json
{
  "error": {
    "code": "ERROR_CODE",
    "message": "Human-readable description"
  }
}
```

## Authentication
- `POST /api/auth/register` (`201`): `{"email", "password", "role"}` (`role` in `customer|restaurant|rider`) -> `{"id", "email", "role", "created_at"}`.
- `POST /api/auth/login` (`200`): `{"email", "password"}` -> `{"access_token", "token_type": "bearer"}`.
- `GET /api/auth/me` (`200`, Bearer): -> `{"id", "email", "role", "created_at"}`.
- `GET /api/auth/admin/ping` (`200`, Bearer + `admin`): -> `{"status": "ok", "user_id", "role"}`.

## Orders
- `POST /api/orders` (`201` / `200` on replay, Bearer + `customer`, `Idempotency-Key` header):
  Request: `{"restaurant_id": 2, "items": [{"name": "Dosa", "qty": 2, "unit_price": "75.00"}]}`
  Response: Order JSON including `id`, `status`, `total`, `payment_status`, timestamps.
- `GET /api/orders/{id}` (`200`, Bearer):
  Accessible by owning customer, owning restaurant, assigned rider, or `admin` (`403` otherwise, `404` if missing).
- `POST /api/orders/{id}/status` (`200`, Bearer):
  Request: `{"status": "ACCEPTED"}`
  Validates role, ownership, payment (`PAID` for `ACCEPTED`), and state machine rules (`409` on illegal transition).

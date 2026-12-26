# API Contracts (M1–M7)

All errors use:
```json
{
  "error": {
    "code": "ERROR_CODE",
    "message": "Human-readable description"
  }
}
```

- **Auth (M1)**: `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`, `GET /api/auth/admin/ping`
- **Orders (M2)**: `POST /api/orders` (`Idempotency-Key`), `GET /api/orders/{id}`, `POST /api/orders/{id}/status`
- **Restaurants**: `GET /api/restaurants`
- **Riders (M3 & M4)**: `POST /api/riders/{id}/location`, `GET /api/riders/{id}/location`, `GET /api/riders/{id}/offers`, `POST /api/riders/{id}/offers/{offerId}/accept`
- **Tracking (M5)**: `GET /api/orders/{id}/track` (SSE `text/event-stream`, supports `Last-Event-ID`)
- **Payments (M6)**: `POST /api/payments/webhook` (`X-Signature: t=...,v1=...`)
- **AI Support (M7)**: `POST /api/support/ask` (`{"order_id", "question"}`)
- **Evaluation**: `POST /api/eval/actors` (requires `EVAL_MODE=true`)

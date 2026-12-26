# Payment Flow (M6)

## Webhook Endpoint
`POST /api/payments/webhook`

- **Signature Verification**: Reads exact raw request body, parses `X-Signature: t=<unix>,v1=<hex>`, rejects timestamps outside `PAYMENT_WEBHOOK_TOLERANCE_SECONDS`, and verifies `HMAC-SHA256(PAYMENT_WEBHOOK_SECRET, "<timestamp>.<raw_body>")` with `hmac.compare_digest`.
- **Idempotency & Persistence**: Inserts into `payment_events` with a `UNIQUE` constraint on `event_id`; duplicate deliveries return `200` idempotently.
- **Order & Amount Validation**: Locks `Order` (`FOR UPDATE`), verifies existence (`404`) and `amount == order.total` (`409` on mismatch), and updates `order.payment_status = 'PAID'` without altering `order.status`.

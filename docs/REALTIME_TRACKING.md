# Real-Time Tracking & ETA (M5)

## SSE Endpoint
`GET /api/orders/{id}/track`

- **Authorization**: Enforces order ownership (`customer`, `restaurant`, assigned `rider`, or `admin`).
- **Event Distribution**: Uses Redis Pub/Sub (`tomato:order:{id}:events`) plus a bounded Redis list (`tomato:order:{id}:log`) for `Last-Event-ID` reconnection replay.
- **Heartbeats & Closure**: Sends periodic heartbeat comments/events (`HEARTBEAT_SECONDS`) and closes the stream automatically when `order.status` reaches `DELIVERED` or `CANCELLED`.
- **ETA Calculation**: `app/services/eta_service.py` computes straight-line Haversine distance divided by `ETA_SPEED_KMH`. Straight-line distance does not account for road networks, traffic, or turn restrictions.

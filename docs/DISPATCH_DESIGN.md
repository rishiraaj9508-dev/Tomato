# Dispatch Design (M4)

## Architecture
When an order transitions to `READY`, `order_service.transition_order_status` inserts a `dispatch_outbox` row inside the **same PostgreSQL transaction** as the order update.

1. **Worker Claiming**: `app/workers/dispatch_worker.py` runs `dispatch_service.process_available()`, reclaiming stale `PROCESSING` rows older than `DISPATCH_LOCK_SECONDS` and locking `PENDING` rows with `FOR UPDATE SKIP LOCKED`.
2. **Candidate Discovery**: Queries `location_service.nearby()` (Redis `GEOSEARCH` within `DISPATCH_RADIUS_KM`) for online riders (non-expired `last_seen`).
3. **PostgreSQL Revalidation**: Locks `RiderProfile` (`FOR UPDATE`), checks `is_available`, active assignments + pending offers `< capacity`, and creates a `RiderOffer` (`expires_at = now + OFFER_TTL_SECONDS`). Partial unique indexes (`uq_rider_offers_one_pending_order`, `uq_rider_offers_one_accepted_order`) guarantee at most one active/accepted offer per order.
4. **Acceptance & Fallback**: `POST /api/riders/{id}/offers/{offerId}/accept` locks both `RiderOffer` and `Order` (`FOR UPDATE`), rechecks expiry, availability, location, radius, and capacity, and assigns `order.rider_id`. Expired offers are marked `EXPIRED` by `expire_offers()` and re-queued in `dispatch_outbox`.

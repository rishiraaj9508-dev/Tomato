# AI Customer Support (M7)

## Endpoint
`POST /api/support/ask` (requires `customer` JWT).

## Grounding & Security Guarantees
- **Identity from JWT**: `customer_id` is always derived from `AuthenticatedUser.id`; the LLM never supplies or overrides `customer_id` or `order_id`.
- **Tool Calling** (`app/services/support_service.py`):
  - `get_order_status(order_id, authenticated_user_id)`
  - `get_rider_location(order_id, authenticated_user_id)`
  - `get_order_eta(order_id, authenticated_user_id)`
  - `get_order_events(order_id, authenticated_user_id)`
  - `classify_delay_reason(order_id, authenticated_user_id)`
- **No Fabricated Facts**:
  - When no live rider location exists in Redis, `eta_seconds` is `null` and never invented.
  - LLM output is checked for consistency against backend order status; if inconsistent or if the LLM provider fails (`LLMError`), the endpoint returns a grounded response built directly from PostgreSQL + Redis facts.
- **Delay Classification**:
  - Categories: `PAYMENT_DELAY`, `RESTAURANT_PREPARATION_DELAY`, `RIDER_ASSIGNMENT_DELAY`, `RIDER_TRAVEL_DELAY`, `UNKNOWN`.
  - Returns `delay_reason`, `evidence`, and `confidence`.

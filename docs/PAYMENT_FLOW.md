# Payment Flow (Planned — Future Milestone)

> **Status**: Webhook verification and payment processing are not yet implemented.

Current M2 behavior:
- `orders.payment_status` is stored separately from `orders.status` (`PENDING`, `PAID`, `FAILED`, default `PENDING`).
- `OrderStateMachine` enforces `payment_status == 'PAID'` before an order can transition to `ACCEPTED`.
- Future milestones will add `POST /api/payments/webhook` with signature verification and idempotent payment state updates.

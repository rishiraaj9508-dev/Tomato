# Order State Machine (M2)

## Valid Transitions

```text
PLACED ──(restaurant, payment_status=PAID)──▶ ACCEPTED ──(restaurant)──▶ READY ──(rider)──▶ PICKED_UP ──(rider)──▶ DELIVERED
  │                                              │                          │
  └──(customer / restaurant / admin)─────────────┴──▶ CANCELLED ◀──(admin)──┘
```

## Rules
- **Payment Dependency**: `PLACED -> ACCEPTED` is rejected with `409 PAYMENT_REQUIRED` unless `payment_status == 'PAID'`.
- **Cancellation**:
  - `PLACED` or `ACCEPTED` -> `CANCELLED`: allowed for owning `customer`, owning `restaurant`, or `admin`.
  - `READY` -> `CANCELLED`: allowed for `admin` only (`409` for other roles).
  - `PICKED_UP`, `DELIVERED`, `CANCELLED`: terminal/non-cancellable (`409 ILLEGAL_TRANSITION`).
- **Concurrency**: Transitions acquire `SELECT ... FOR UPDATE` inside a database transaction and record an `OrderEvent` plus status-specific timestamp (`accepted_at`, `ready_at`, `picked_up_at`, `delivered_at`, `cancelled_at`).

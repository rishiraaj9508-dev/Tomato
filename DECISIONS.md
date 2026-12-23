# Decisions

| Chose | Rejected | Change my mind if | Edit |
|---|---|---|---|
| FastAPI, one deployable | Microservices | Location writes swamp the API | app/main.py |
| Plain SQL (psycopg) | ORM | Queries become repetitive | app/orders.py |
| Own JWT auth, 1 hour, no refresh | Auth provider | This becomes a real product | app/auth.py |
| Guarded UPDATE for status changes | Read, check, then write | Rules need data from many tables | RULES in app/orders.py |
| Idempotency by unique key + request hash | Check before insert (races) | Keys must expire | create() |
| Cancel: PLACED/ACCEPTED; READY is admin only | Cancel any time | Problem statement says otherwise | change_status() |
| schema.sql run at startup | Migrations | A live table needs altering (editing the file will NOT alter it) | schema.sql |

## Known gaps
- Login is not rate limited.
- Signup reveals whether an email exists.
- `/orders/{id}/dev/{rider_id}` is a temporary stand-in. Remove before submitting.
- No OTP, dispatch, rider capacity or payment webhook yet.
- A retried create returns the order's current state, not the first response.

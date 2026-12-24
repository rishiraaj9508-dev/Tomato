# Testing Strategy (M1 & M2)

- **Framework**: `pytest` + FastAPI `TestClient` against PostgreSQL (`TEST_DATABASE_URL`).
- **Isolation**: Session-scoped schema creation (`Base.metadata.create_all`) and per-test `TRUNCATE ... RESTART IDENTITY CASCADE` in `tests/conftest.py`.
- **Coverage**:
  - `tests/test_auth.py`: Login, invalid credentials, expired/missing/invalid JWT, role authorization (`403`), admin access, `password_hash` non-exposure, admin self-registration rejection.
  - `tests/test_orders.py`: Order creation, idempotent replay (`200`), concurrent duplicate creation (`ThreadPoolExecutor`), key reuse with different payload (`409`), unauthorized order access (`401`/`403`), concurrent status updates (`FOR UPDATE` locking).
  - `tests/test_state_machine.py`: Full happy-path lifecycle + timestamps, payment-before-acceptance guard (`409`), illegal transitions (`409`), cancellation rules.
  - `tests/test_flow.py`: End-to-end order lifecycle integration flow.

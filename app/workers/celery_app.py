"""Dispatch does not use Celery.

Assignment work is stored in the PostgreSQL `dispatch_outbox` table in the
same transaction as the READY transition, then claimed by
`python -m app.workers.dispatch_worker` with FOR UPDATE SKIP LOCKED.
Redis is used for rider GEO and pub/sub, not as the source of assignment truth.
"""

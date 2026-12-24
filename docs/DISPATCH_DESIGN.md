# Dispatch Design (Planned — Future Milestone M3/M4)

> **Status**: Not yet implemented. Reserved for future milestones after M1 and M2.

Planned components:
- Rider availability and geospatial lookup via Redis (`app/services/location_service.py`, `app/integrations/redis_client.py`).
- Asynchronous rider assignment worker (`app/workers/dispatch_worker.py`, `app/services/dispatch_service.py`) triggered outside HTTP request handlers.
- Concurrency-safe rider claiming using database transactions.

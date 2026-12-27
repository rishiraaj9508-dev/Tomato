"""Rate limiter — applied only to /api/auth/login (20/minute per IP).

No default limit is set so all other routes are unrestricted.
Uses X-Forwarded-For when present so it works correctly behind Render's proxy.
"""
from slowapi import Limiter
from starlette.requests import Request


def _get_real_ip(request: Request) -> str:
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


# No default_limits — only routes decorated with @limiter.limit(...) are throttled.
limiter = Limiter(key_func=_get_real_ip)

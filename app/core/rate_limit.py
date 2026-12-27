"""Shared slowapi limiter instance.

Uses X-Forwarded-For when present (Render, Vercel, nginx proxies all set it),
falling back to the direct remote address. This ensures rate limits work
correctly behind a reverse proxy where all connections appear to come from
the same internal IP.
"""
from slowapi import Limiter
from starlette.requests import Request


def _get_real_ip(request: Request) -> str:
    # Render / most proxies set X-Forwarded-For: <client>, <proxy1>, ...
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        # First IP in the chain is the original client
        return forwarded_for.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


limiter = Limiter(key_func=_get_real_ip, default_limits=["200/minute"])

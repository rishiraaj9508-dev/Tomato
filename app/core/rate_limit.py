"""Shared slowapi limiter instance.

Import this module wherever you need ``@limiter.limit(...)`` decorators.
The limiter is attached to ``app.state`` in ``app/main.py``; this module
exists solely to avoid circular imports.
"""
from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address, default_limits=["200/minute"])

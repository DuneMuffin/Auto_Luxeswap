"""
File-based description cache. Each item is stored as an individual HTML file
so read/write is O(1) regardless of cache size.

Layout: cache/{item_id}.html
TTL is determined by the file's modification time.
"""

import logging
import os
from datetime import datetime, timedelta, timezone

log = logging.getLogger(__name__)
CACHE_DIR = os.path.join(os.path.dirname(__file__), "cache")


def _path(item_id: str) -> str:
    return os.path.join(CACHE_DIR, f"{item_id}.html")


def get(item_id: str, ttl_hours: float = 168) -> str | None:
    """Returns cached description HTML if present and fresh, else None."""
    p = _path(item_id)
    if not os.path.exists(p):
        return None
    mtime = datetime.fromtimestamp(os.path.getmtime(p), tz=timezone.utc)
    if datetime.now(timezone.utc) - mtime > timedelta(hours=ttl_hours):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def put(item_id: str, description_html: str) -> None:
    """Stores a description in the cache."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    p = _path(item_id)
    with open(p, "w", encoding="utf-8") as f:
        f.write(description_html)


def evict_old(ttl_hours: float = 168) -> int:
    """Removes entries older than ttl_hours. Returns count removed."""
    if not os.path.isdir(CACHE_DIR):
        return 0
    cutoff = datetime.now(timezone.utc) - timedelta(hours=ttl_hours)
    removed = 0
    for fname in os.listdir(CACHE_DIR):
        if not fname.endswith(".html"):
            continue
        p = os.path.join(CACHE_DIR, fname)
        mtime = datetime.fromtimestamp(os.path.getmtime(p), tz=timezone.utc)
        if mtime < cutoff:
            os.remove(p)
            removed += 1
    return removed

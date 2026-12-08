"""
Feed guard — detects stale price feed and pauses status changes.

data_status values: "fresh" | "delayed" | "stale"
- fresh:   last tick within FRESH_THRESHOLD seconds
- delayed: last tick within STALE_THRESHOLD seconds
- stale:   last tick older than STALE_THRESHOLD seconds
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

FRESH_THRESHOLD_SECS  = 120   # 2 minutes → still "fresh"
DELAYED_THRESHOLD_SECS = 300  # 5 minutes → "delayed"
# Beyond DELAYED_THRESHOLD → "stale" — status changes are paused


class FeedGuard:
    """
    Tracks last-seen price-feed timestamp and reports data_status.

    Usage:
        guard = FeedGuard()
        guard.record_tick()           # call on every price update received
        if guard.is_feed_fresh():
            engine.on_price_tick(...)
        status_text = guard.data_status()  # "fresh" | "delayed" | "stale"
    """

    def __init__(
        self,
        fresh_threshold: int = FRESH_THRESHOLD_SECS,
        delayed_threshold: int = DELAYED_THRESHOLD_SECS,
    ):
        self._last_tick: Optional[datetime] = None
        self._lock = threading.Lock()
        self._fresh_td  = timedelta(seconds=fresh_threshold)
        self._delayed_td = timedelta(seconds=delayed_threshold)

    def record_tick(self, at: Optional[datetime] = None):
        """Record a feed tick. Call this every time a price update arrives."""
        with self._lock:
            self._last_tick = at or datetime.now(IST)

    def age_seconds(self, now: Optional[datetime] = None) -> Optional[float]:
        """Return seconds since last tick, or None if no tick yet."""
        with self._lock:
            last = self._last_tick
        if last is None:
            return None
        now = now or datetime.now(IST)
        return (now - last).total_seconds()

    def data_status(self, now: Optional[datetime] = None) -> str:
        """Return 'fresh', 'delayed', or 'stale'."""
        age = self.age_seconds(now)
        if age is None:
            return "stale"
        if age <= self._fresh_td.total_seconds():
            return "fresh"
        if age <= self._delayed_td.total_seconds():
            return "delayed"
        return "stale"

    def is_feed_fresh(self, now: Optional[datetime] = None) -> bool:
        """True when status is 'fresh' — safe to process price ticks."""
        return self.data_status(now) == "fresh"

    def banner_text(self, now: Optional[datetime] = None) -> Optional[str]:
        """
        Returns a user-facing banner string when the feed is not fresh.
        Returns None when the feed is healthy (no banner needed).
        """
        status = self.data_status(now)
        if status == "fresh":
            return None
        age = self.age_seconds(now)
        age_str = f"{int(age)}s ago" if age is not None else "unknown"
        if status == "delayed":
            return f"⚠️ Live data delayed — last update {age_str}"
        return f"🔴 Live data stale — last update {age_str}. Status changes paused."

    def last_tick_iso(self) -> Optional[str]:
        with self._lock:
            return self._last_tick.isoformat() if self._last_tick else None

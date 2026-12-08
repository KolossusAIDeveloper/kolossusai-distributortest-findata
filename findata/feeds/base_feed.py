"""
Base interface for all external market data feeds (US, Asia, Forex).
Every concrete feed must implement fetch() and returns a FeedResult.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Optional

import pandas as pd


@dataclass
class FeedResult:
    """Standardised result from any feed fetch."""
    feed_name: str
    success: bool
    data: Optional[Dict[str, Any]] = None          # key → value or DataFrame
    stale: bool = False
    error: Optional[str] = None
    source: str = "unknown"
    fetched_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    cache_hit: bool = False

    def to_dict(self) -> Dict:
        d = {k: v for k, v in self.__dict__.items() if k != "data"}
        # Serialise data: DataFrames → row count, everything else → repr
        if self.data:
            d["data_summary"] = {
                k: (len(v) if isinstance(v, pd.DataFrame) else v)
                for k, v in self.data.items()
            }
        return d


class BaseFeed:
    """
    Abstract base for all Phase 1B feeds.
    Subclasses override _fetch_live(); this class handles caching and retries.
    """

    FEED_NAME: str = "base"
    CACHE_TTL_SECONDS: int = 3600          # 1 hour default
    MAX_RETRIES: int = 3
    RETRY_BACKOFF_BASE: float = 2.0        # exponential back-off

    def __init__(self, cache_dir: Path):
        self.cache_dir = Path(cache_dir) / self.FEED_NAME
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    # ── Public API ──────────────────────────────────────────────────────────

    def fetch(self, as_of: Optional[date] = None) -> FeedResult:
        """
        Fetch with cache-then-live strategy and exponential-backoff retries.
        as_of: date key for cache partitioning (defaults to today).
        """
        as_of = as_of or date.today()
        cache_path = self._cache_path(as_of)

        cached = self._load_cache(cache_path)
        if cached is not None:
            cached.cache_hit = True
            return cached

        last_error = None
        for attempt in range(self.MAX_RETRIES):
            try:
                result = self._fetch_live(as_of)
                if result.success:
                    self._save_cache(cache_path, result)
                    return result
                last_error = result.error
            except Exception as exc:
                last_error = str(exc)
            if attempt < self.MAX_RETRIES - 1:
                time.sleep(self.RETRY_BACKOFF_BASE ** attempt)

        # Return stale cache if available, else failure
        stale = self._load_stale_cache()
        if stale:
            stale.stale = True
            stale.error = f"Live fetch failed: {last_error}; using stale cache"
            return stale

        return FeedResult(
            feed_name=self.FEED_NAME,
            success=False,
            error=f"All {self.MAX_RETRIES} attempts failed. Last error: {last_error}",
            stale=False,
        )

    def _fetch_live(self, as_of: date) -> FeedResult:
        raise NotImplementedError

    # ── Cache helpers ───────────────────────────────────────────────────────

    def _cache_path(self, as_of: date) -> Path:
        return self.cache_dir / f"{as_of.isoformat()}.json"

    def _load_cache(self, path: Path) -> Optional[FeedResult]:
        if not path.exists():
            return None
        try:
            with open(path) as f:
                raw = json.load(f)
            age = time.time() - raw.get("_saved_at", 0)
            if age > self.CACHE_TTL_SECONDS:
                return None
            result = FeedResult(
                feed_name=raw["feed_name"],
                success=raw["success"],
                data={k: v for k, v in raw.get("data", {}).items()},
                stale=raw.get("stale", False),
                source=raw.get("source", "cache"),
                fetched_at=raw.get("fetched_at", ""),
                cache_hit=False,
            )
            return result
        except Exception:
            return None

    def _save_cache(self, path: Path, result: FeedResult) -> None:
        try:
            payload = result.to_dict()
            payload["_saved_at"] = time.time()
            # Also persist the numeric/scalar data values
            if result.data:
                payload["data"] = {
                    k: (v.to_dict(orient="records") if isinstance(v, pd.DataFrame) else v)
                    for k, v in result.data.items()
                }
            tmp = path.with_suffix(".tmp")
            with open(tmp, "w") as f:
                json.dump(payload, f, default=str)
            tmp.rename(path)
        except Exception:
            pass  # Cache write failure is non-fatal

    def _load_stale_cache(self) -> Optional[FeedResult]:
        """Return the most recent cache file regardless of TTL."""
        files = sorted(self.cache_dir.glob("*.json"), reverse=True)
        for f in files:
            try:
                with open(f) as fh:
                    raw = json.load(fh)
                return FeedResult(
                    feed_name=raw["feed_name"],
                    success=True,
                    data=raw.get("data", {}),
                    stale=True,
                    source="stale_cache",
                    fetched_at=raw.get("fetched_at", ""),
                )
            except Exception:
                continue
        return None

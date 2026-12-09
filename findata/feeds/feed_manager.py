"""
FeedManager — orchestrates all Phase 1B feeds with mock/live switching.

Usage:
    mgr = FeedManager(cache_dir=Path("data/feeds"), use_mock=True)
    result = mgr.fetch_all(as_of=date.today())
"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import Dict, Optional

from .base_feed import FeedResult
from .us_markets import USMarketsFeed, USMarketsMockFeed
from .asia_markets import AsiaMarketsFeed, AsiaMarketsMockFeed


class FeedManager:
    """
    Single entry point for all external market data feeds.
    Set use_mock=True for offline / testing. Live mode requires yfinance.
    """

    def __init__(self, cache_dir: Path, use_mock: bool = False):
        self.cache_dir = Path(cache_dir)
        self.use_mock = use_mock

        if use_mock:
            self.us_feed = USMarketsMockFeed(cache_dir)
            self.asia_feed = AsiaMarketsMockFeed(cache_dir)
        else:
            self.us_feed = USMarketsFeed(cache_dir)
            self.asia_feed = AsiaMarketsFeed(cache_dir)

    def fetch_us(self, as_of: Optional[date] = None) -> FeedResult:
        return self.us_feed.fetch(as_of or date.today())

    def fetch_asia(self, as_of: Optional[date] = None) -> FeedResult:
        return self.asia_feed.fetch(as_of or date.today())

    def fetch_all(self, as_of: Optional[date] = None) -> Dict[str, FeedResult]:
        """Fetch all feeds. Returns dict of feed_name → FeedResult."""
        as_of = as_of or date.today()
        return {
            "us_markets": self.fetch_us(as_of),
            "asia_markets": self.fetch_asia(as_of),
        }

    def status_summary(self, results: Dict[str, FeedResult]) -> Dict:
        """Return a compact status dict suitable for circuit-breaker consumption."""
        summary = {}
        for name, r in results.items():
            summary[name] = {
                "success": r.success,
                "stale": r.stale,
                "cache_hit": r.cache_hit,
                "source": r.source,
                "error": r.error,
                "fetched_at": r.fetched_at,
            }
        return summary

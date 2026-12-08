"""
US/Global scoring module — thin adapter from Phase 3 US/Global mapper
into the Phase 2A scoring engine interface.
"""

from __future__ import annotations
from typing import Optional, Tuple
from .base import BaseScoringModule


class USGlobalModule(BaseScoringModule):
    """
    Wraps the Phase 3 USGlobalMapper for use in the composite scoring engine.

    Expected data keys:
      feed_data    : dict  — from FeedManager; None → uses mock data
      sector_hint  : str   — NSE sector string (optional)
      for_date     : date  (optional)
    """

    def score(self, symbol: str, data: dict) -> Tuple[Optional[float], dict]:
        from findata.phase3.us_global_mapper import USGlobalMapper
        from datetime import date

        mapper = USGlobalMapper()
        feed_data = data.get("feed_data")  # None → mock used inside mapper
        sector_hint = data.get("sector_hint")
        for_date = data.get("for_date", date.today())

        if feed_data is None:
            feed_data = USGlobalMapper.mock_feed_data()

        result = mapper.score_stock(
            symbol=symbol,
            feed_data=feed_data,
            sector_hint=sector_hint,
            date_str=for_date.isoformat() if hasattr(for_date, "isoformat") else str(for_date),
        )

        if result.stock_score is None:
            return None, {"reason": "sector unknown or no feed data", "data_status": result.data_status}

        return result.stock_score, {
            "sector": result.stock_sector,
            "data_status": result.data_status,
            "signals_used": result.sector_scores.get(
                result.stock_sector, type("x", (), {"signals_used": 0})()
            ).signals_used if result.stock_sector else 0,
        }

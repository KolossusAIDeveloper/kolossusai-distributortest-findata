"""
News & Events scoring module — thin adapter from Phase 3 event tagger
into the Phase 2A scoring engine interface.
"""

from __future__ import annotations
from typing import Optional, Tuple
from .base import BaseScoringModule


class NewsEventsModule(BaseScoringModule):
    """
    Wraps the Phase 3 EventTagger for use in the composite scoring engine.

    Expected data keys:
      announcements : list[dict]  — {title, body, source, published_at}
      ban_list      : list[str]
      for_date      : date  (optional)
    """

    def score(self, symbol: str, data: dict) -> Tuple[Optional[float], dict]:
        from findata.phase3.event_tagger import EventTagger
        from datetime import date

        tagger = EventTagger()
        announcements = data.get("announcements", [])
        ban_list = data.get("ban_list", [])
        for_date = data.get("for_date", date.today())

        result = tagger.tag_symbol(
            symbol=symbol,
            announcements=announcements,
            for_date=for_date,
            ban_list=ban_list,
        )

        if result.is_vetoed:
            return None, {
                "vetoed": True,
                "veto_reason": result.veto_reason,
                "tags": result.aggregate_tags,
            }

        return result.score_signal, {
            "vetoed": False,
            "tags": result.aggregate_tags,
            "announcement_count": len(result.announcements),
            "score_signal": result.score_signal,
        }

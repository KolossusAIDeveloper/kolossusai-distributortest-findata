"""
Phase 3 pipeline entry point.

phase3_pipeline(symbol, date, announcements, feed_data, ...)
  → structured dict with event tags, LLM summary, US/global score,
    ready to merge into the composite scoring engine.
"""

from __future__ import annotations

from datetime import date as date_type
from typing import Optional

from .event_tagger import EventTagger
from .llm_summarizer import LLMSummarizer
from .us_global_mapper import USGlobalMapper


_tagger = EventTagger()
_summarizer = LLMSummarizer()
_mapper = USGlobalMapper()


def phase3_pipeline(
    symbol: str,
    for_date: Optional[date_type] = None,
    announcements: Optional[list[dict]] = None,
    feed_data: Optional[dict] = None,
    ban_list: Optional[list[str]] = None,
    sector_hint: Optional[str] = None,
    summary_cache: Optional[dict] = None,
) -> dict:
    """
    Run all three Phase 3 modules for one symbol.

    Parameters
    ----------
    symbol          NSE symbol string (e.g. "RELIANCE")
    for_date        Trading date; defaults to today
    announcements   List of {title, body, source, published_at} dicts.
                    Pass [] when no announcements are available.
    feed_data       Dict from FeedManager.  Pass None to use mock data.
    ban_list        F&O ban list; vetoes the stock if it appears here.
    sector_hint     NSE sector string from bhavcopy (optional).
    summary_cache   Mutable dict for caching LLM summaries across calls.

    Returns
    -------
    {
      "symbol": str,
      "date": str,
      "news_events": {
          "score": float | None,      # [-1, +1]
          "is_vetoed": bool,
          "veto_reason": str | None,
          "tags": list[str],
          "summaries": list[str],     # one per announcement
          "llm_used": bool,
          "detail": dict,
      },
      "us_global": {
          "score": float | None,
          "sector": str | None,
          "data_status": str,
          "sector_scores": dict,      # all sectors, for heatmap
          "detail": dict,
      },
      "composite_inputs": {           # ready to merge into scoring engine
          "news_events_score": float | None,
          "us_global_score": float | None,
      }
    }
    """
    if for_date is None:
        for_date = date_type.today()
    date_str = for_date.isoformat()

    if announcements is None:
        announcements = []

    if feed_data is None:
        feed_data = USGlobalMapper.mock_feed_data()

    # --- 1. Event tagging ---
    tag_result = _tagger.tag_symbol(
        symbol=symbol,
        announcements=announcements,
        for_date=for_date,
        ban_list=ban_list,
    )

    # --- 2. LLM summaries (one per announcement) ---
    summaries: list[str] = []
    llm_used_any = False
    for ann in announcements:
        tags = []
        # find this announcement's tags from tag_result
        for ta in tag_result.announcements:
            if ta.raw_title == ann.get("title", ""):
                tags = ta.tags
                break
        sr = _summarizer.summarize(
            title=ann.get("title", ""),
            body=ann.get("body", ""),
            tags=tags,
            cache=summary_cache,
        )
        summaries.append(sr.summary)
        if sr.llm_used:
            llm_used_any = True

    # --- 3. US/Global mapping ---
    us_result = _mapper.score_stock(
        symbol=symbol,
        feed_data=feed_data,
        sector_hint=sector_hint,
        date_str=date_str,
    )

    # News score: None if vetoed (the scoring engine treats None as "skip")
    news_score = None if tag_result.is_vetoed else tag_result.score_signal

    return {
        "symbol": symbol,
        "date": date_str,
        "news_events": {
            "score": news_score,
            "is_vetoed": tag_result.is_vetoed,
            "veto_reason": tag_result.veto_reason,
            "tags": tag_result.aggregate_tags,
            "summaries": summaries,
            "llm_used": llm_used_any,
            "detail": tag_result.score_detail,
        },
        "us_global": {
            "score": us_result.stock_score,
            "sector": us_result.stock_sector,
            "data_status": us_result.data_status,
            "sector_scores": {
                s: {"score": v.score, "signals_used": v.signals_used}
                for s, v in us_result.sector_scores.items()
            },
            "detail": us_result.detail,
        },
        "composite_inputs": {
            "news_events_score": news_score,
            "us_global_score": us_result.stock_score,
        },
    }

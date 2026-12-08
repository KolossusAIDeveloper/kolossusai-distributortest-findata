"""
Scoring engine — registers all modules with their weights.

Weights (sum to 1.0):
  news_events   : 0.25  (Phase 3)
  us_global     : 0.20  (Phase 3)
  derivatives   : 0.25  (Phase 2A)
  technicals    : 0.30  (Phase 2A)
"""

from .technical import TechnicalModule
from .derivatives import DerivativesModule
from .news_events_module import NewsEventsModule
from .us_global_module import USGlobalModule

SCORING_MODULES = [
    ("technicals",   TechnicalModule,   0.30),
    ("derivatives",  DerivativesModule, 0.25),
    ("news_events",  NewsEventsModule,  0.25),
    ("us_global",    USGlobalModule,    0.20),
]


def score_stock(symbol: str, data: dict) -> dict:
    """
    Run all registered modules and return sub-scores + composite.

    data dict keys:
      Phase 2A:
        bhavcopy_history  : pd.DataFrame
        fo_bhavcopy       : pd.DataFrame
        ban_list          : list[str]
        participant_oi    : pd.DataFrame
        fii_dii           : pd.DataFrame
      Phase 3 (new):
        announcements     : list[dict]  {title,body,source,published_at}
        feed_data         : dict        from FeedManager (None → mock)
        sector_hint       : str         NSE sector string (optional)
        for_date          : date        (optional)

    Returns:
      {
        "symbol": str,
        "technicals": float | None,
        "derivatives": float | None,
        "news_events": float | None,
        "us_global": float | None,
        "composite": float | None,
        "effective_weight": float,
        "details": { module_name: detail_dict }
      }
    """
    result = {"symbol": symbol, "details": {}}
    scores: dict[str, tuple[float, float]] = {}
    effective_weight = 0.0

    for name, ModClass, weight in SCORING_MODULES:
        mod = ModClass()
        try:
            score, detail = mod.score(symbol, data)
        except Exception as e:
            score, detail = None, {"error": str(e)}

        result[name] = score
        result["details"][name] = detail

        if score is not None:
            scores[name] = (score, weight)
            effective_weight += weight

    if effective_weight > 0:
        composite = sum(s * w for s, w in scores.values()) / effective_weight
        composite = max(-1.0, min(1.0, composite))
    else:
        composite = None

    result["composite"] = composite
    result["effective_weight"] = effective_weight
    return result

"""
Scoring engine — registers all scoring modules with their weights.

Weights (sum to 1.0):
  news_events   : 0.25  (Phase 3)
  us_global     : 0.20  (Phase 3)
  derivatives   : 0.25  (Phase 2A)
  technicals    : 0.30  (Phase 2A)
"""

from .technical import TechnicalModule
from .derivatives import DerivativesModule

# Registry: (module_class, weight)
SCORING_MODULES = [
    ("technicals", TechnicalModule, 0.30),
    ("derivatives", DerivativesModule, 0.25),
    # Phase 3 will add:
    # ("news_events", NewsEventsModule, 0.25),
    # ("us_global", USGlobalModule, 0.20),
]


def score_stock(symbol: str, data: dict) -> dict:
    """
    Run all registered modules for a symbol and return sub-scores + composite.

    data dict keys expected:
      - bhavcopy_history: pd.DataFrame (20+ rows, columns per mock adapter)
      - fo_bhavcopy: pd.DataFrame (today's F&O row for this symbol, or empty)
      - ban_list: list[str] of banned symbols
      - participant_oi: pd.DataFrame (today)
      - fii_dii: pd.DataFrame (today)

    Returns:
      {
        "symbol": str,
        "technicals": float | None,
        "derivatives": float | None,
        "composite": float | None,   # weighted sum of available modules
        "effective_weight": float,   # sum of weights of non-None modules
        "details": { module_name: detail_dict }
      }
    """
    result = {
        "symbol": symbol,
        "details": {},
    }

    scores = {}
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

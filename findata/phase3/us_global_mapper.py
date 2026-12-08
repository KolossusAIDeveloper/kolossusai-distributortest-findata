"""
US/Global Sector Mapper — Phase 3.

Maps US and global market signals to Indian sectors and computes a
weighted directional score per Indian sector in [-1, +1].

Signals used
------------
  US indices  : S&P 500, Nasdaq, Dow Jones
  Volatility  : VIX (inverted — high VIX → negative signal)
  Rates/FX    : US 10Y yield, DXY
  Commodities : Crude WTI, Gold, Silver, Copper, Aluminium
  ADRs        : INFY, WIT (IT), HDB, IBN (Financials), RDY (Pharma)
  Sector ETFs : XLK, XLF, XLE, XLV, XLI, XLB
  Asia        : Nikkei, Hang Seng, KOSPI, Shanghai
  Gift Nifty  : proxy for Nifty gap-up / gap-down

Indian sector taxonomy
----------------------
  IT, FINANCIALS, PHARMA, ENERGY, METALS, FMCG, AUTO,
  REALTY, INFRA, CHEMICALS, AVIATION, PAINTS

For each Indian sector we maintain a list of (signal_key, weight, direction)
entries.  direction is +1 (same direction as signal) or -1 (inverse).

The final sector score is the weighted average of available signals.
The composite US/Global module score for a *stock* is the score of its
primary sector.  The stock-to-sector mapping is provided by the caller
(derived from the NSE bhavcopy sector field or a static lookup).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional


# ---------------------------------------------------------------------------
# Sector correlation table
# ---------------------------------------------------------------------------
# Each entry: (signal_key, weight, direction)
# signal_key must match keys returned by USMarketsFeed / AsiaMarketsFeed.
# direction: +1 → signal and Indian sector move together; -1 → inverse.

SECTOR_MAP: dict[str, list[tuple[str, float, int]]] = {
    "IT": [
        ("NASDAQ",   0.35, +1),
        ("INFY",     0.20, +1),
        ("WIT",      0.15, +1),
        ("SP500",    0.10, +1),
        ("DXY",      0.10, +1),   # strong USD → higher INR revenues
        ("US_10Y",   0.10, -1),   # high yields compress tech multiples
    ],
    "FINANCIALS": [
        ("SP500",    0.25, +1),
        ("HDB",      0.20, +1),
        ("IBN",      0.20, +1),
        ("XLF",      0.15, +1),
        ("US_10Y",   0.10, +1),   # steeper yield curve → bank NIM expansion
        ("DXY",      0.10, -1),   # strong USD → tighter EM liquidity
    ],
    "PHARMA": [
        ("RDY",      0.30, +1),
        ("XLV",      0.25, +1),
        ("SP500",    0.15, +1),
        ("DXY",      0.20, +1),   # USD revenue boost for exporters
        ("US_10Y",   0.10, -1),
    ],
    "ENERGY": [
        ("CRUDE_WTI", 0.50, +1),
        ("XLE",       0.25, +1),
        ("SP500",     0.15, +1),
        ("DXY",       0.10, -1),  # crude priced in USD; strong DXY → lower crude
    ],
    "METALS": [
        ("COPPER",    0.25, +1),
        ("ALUMINIUM", 0.20, +1),
        ("GOLD",      0.15, +1),
        ("XLB",       0.20, +1),
        ("SP500",     0.10, +1),
        ("DXY",       0.10, -1),
    ],
    "FMCG": [
        ("SP500",     0.30, +1),
        ("GOLD",      0.15, -1),  # gold rally = risk-off; FMCG defensive
        ("VIX",       0.20, -1),  # high VIX = flight to defensive
        ("CRUDE_WTI", 0.20, -1),  # input cost pressure
        ("DXY",       0.15, +1),
    ],
    "AUTO": [
        ("SP500",     0.25, +1),
        ("CRUDE_WTI", 0.25, -1),  # fuel cost / sentiment
        ("XLI",       0.20, +1),
        ("COPPER",    0.15, +1),  # industrial demand proxy
        ("DXY",       0.15, -1),
    ],
    "REALTY": [
        ("SP500",     0.30, +1),
        ("US_10Y",   0.35, -1),  # rate-sensitive sector
        ("DXY",       0.20, -1),
        ("VIX",       0.15, -1),
    ],
    "INFRA": [
        ("SP500",     0.25, +1),
        ("XLI",       0.25, +1),
        ("COPPER",    0.20, +1),
        ("CRUDE_WTI", 0.15, -1),
        ("US_10Y",   0.15, -1),
    ],
    "CHEMICALS": [
        ("SP500",     0.25, +1),
        ("CRUDE_WTI", 0.25, -1),  # feedstock cost
        ("XLB",       0.20, +1),
        ("DXY",       0.15, +1),
        ("COPPER",    0.15, +1),
    ],
    "AVIATION": [
        ("SP500",     0.25, +1),
        ("CRUDE_WTI", 0.45, -1),  # jet fuel
        ("VIX",       0.15, -1),
        ("DXY",       0.15, -1),
    ],
    "PAINTS": [
        ("CRUDE_WTI", 0.35, -1),  # crude-derived raw materials
        ("SP500",     0.20, +1),
        ("XLB",       0.20, +1),
        ("COPPER",    0.15, +1),
        ("DXY",       0.10, +1),
    ],
}

# Map NSE sector strings (from bhavcopy / static lookup) to taxonomy keys.
# Keep lower-case for matching.
NSE_SECTOR_ALIASES: dict[str, str] = {
    "information technology": "IT",
    "it": "IT",
    "technology": "IT",
    "software": "IT",
    "bank": "FINANCIALS",
    "banking": "FINANCIALS",
    "finance": "FINANCIALS",
    "financial services": "FINANCIALS",
    "nbfc": "FINANCIALS",
    "pharma": "PHARMA",
    "pharmaceutical": "PHARMA",
    "healthcare": "PHARMA",
    "oil": "ENERGY",
    "energy": "ENERGY",
    "gas": "ENERGY",
    "petroleum": "ENERGY",
    "metal": "METALS",
    "steel": "METALS",
    "mining": "METALS",
    "aluminium": "METALS",
    "fmcg": "FMCG",
    "consumer goods": "FMCG",
    "consumer staples": "FMCG",
    "automobile": "AUTO",
    "auto": "AUTO",
    "realty": "REALTY",
    "real estate": "REALTY",
    "infrastructure": "INFRA",
    "infra": "INFRA",
    "construction": "INFRA",
    "chemical": "CHEMICALS",
    "chemicals": "CHEMICALS",
    "aviation": "AVIATION",
    "airline": "AVIATION",
    "paints": "PAINTS",
    "cement": "INFRA",
}

# Static stock → sector fallback for common NSE names
STOCK_SECTOR_STATIC: dict[str, str] = {
    "RELIANCE": "ENERGY",
    "TCS": "IT",
    "HDFCBANK": "FINANCIALS",
    "INFY": "IT",
    "ICICIBANK": "FINANCIALS",
    "HINDUNILVR": "FMCG",
    "SBIN": "FINANCIALS",
    "BHARTIARTL": "IT",
    "KOTAKBANK": "FINANCIALS",
    "ITC": "FMCG",
    "LT": "INFRA",
    "AXISBANK": "FINANCIALS",
    "ASIANPAINT": "PAINTS",
    "MARUTI": "AUTO",
    "SUNPHARMA": "PHARMA",
    "TITAN": "FMCG",
    "BAJFINANCE": "FINANCIALS",
    "WIPRO": "IT",
    "NESTLEIND": "FMCG",
    "ULTRACEMCO": "INFRA",
    "ONGC": "ENERGY",
    "NTPC": "ENERGY",
    "POWERGRID": "INFRA",
    "HCLTECH": "IT",
    "TECHM": "IT",
    "DRREDDY": "PHARMA",
    "CIPLA": "PHARMA",
    "DIVISLAB": "PHARMA",
    "TATASTEEL": "METALS",
    "JSWSTEEL": "METALS",
    "HINDALCO": "METALS",
    "COALINDIA": "ENERGY",
    "INDIGO": "AVIATION",
    "SPICEJET": "AVIATION",
    "PIDILITIND": "CHEMICALS",
    "BERGEPAINT": "PAINTS",
    "DLF": "REALTY",
    "GODREJPROP": "REALTY",
    "BAJAJFINSV": "FINANCIALS",
    "M&M": "AUTO",
    "TATAMOTORS": "AUTO",
    "HEROMOTOCO": "AUTO",
    "EICHERMOT": "AUTO",
    "APOLLOHOSP": "PHARMA",
    "ADANIENT": "INFRA",
    "ADANIPORTS": "INFRA",
}


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class SectorScore:
    sector: str
    score: float                 # [-1, +1]
    signals_used: int
    signals_available: int
    detail: dict                 # signal_key → (raw_pct_change, contribution)


@dataclass
class USGlobalResult:
    date: str
    sector_scores: dict[str, SectorScore]  # sector → SectorScore
    stock_score: Optional[float]            # score for the queried stock's sector
    stock_sector: Optional[str]
    data_status: str                        # "fresh" | "stale" | "unavailable"
    detail: dict


# ---------------------------------------------------------------------------
# Mapper
# ---------------------------------------------------------------------------

class USGlobalMapper:
    """
    Compute US/Global sector scores from cached feed data.

    feed_data: dict produced by FeedManager or the mock adapter.
      Expected keys (all optional — mapper degrades gracefully):
        "us_markets": dict of signal_key → {close, prev_close, pct_change, ...}
        "asia_markets": dict of signal_key → {close, prev_close, pct_change, ...}
    """

    def compute_sector_score(
        self,
        sector: str,
        feed_data: dict,
    ) -> SectorScore:
        correlations = SECTOR_MAP.get(sector, [])
        if not correlations:
            return SectorScore(sector=sector, score=0.0,
                               signals_used=0, signals_available=0, detail={})

        us = feed_data.get("us_markets", {})
        asia = feed_data.get("asia_markets", {})
        combined = {**us, **asia}

        total_weight = 0.0
        weighted_sum = 0.0
        detail: dict = {}
        signals_used = 0

        for sig_key, weight, direction in correlations:
            sig_data = combined.get(sig_key)
            if sig_data is None:
                continue

            pct = sig_data.get("pct_change")
            if pct is None:
                continue

            # Normalise pct_change to [-1, +1]:
            # Treat ±3% as the ±1 boundary (most daily moves fall inside).
            normalised = max(-1.0, min(1.0, pct / 3.0))
            contribution = normalised * direction * weight

            detail[sig_key] = {
                "pct_change": round(pct, 4),
                "direction": direction,
                "weight": weight,
                "contribution": round(contribution, 4),
            }
            weighted_sum += contribution
            total_weight += weight
            signals_used += 1

        if total_weight == 0:
            score = 0.0
        else:
            score = max(-1.0, min(1.0, weighted_sum / total_weight))

        return SectorScore(
            sector=sector,
            score=round(score, 4),
            signals_used=signals_used,
            signals_available=len(correlations),
            detail=detail,
        )

    def score_stock(
        self,
        symbol: str,
        feed_data: dict,
        sector_hint: Optional[str] = None,
        date_str: str = "",
    ) -> USGlobalResult:
        """
        Compute US/Global score for a specific stock.

        sector_hint: NSE sector string from bhavcopy; if None we fall back
        to the static STOCK_SECTOR_STATIC lookup.
        """
        # Resolve sector
        sector = None
        if sector_hint:
            sector = NSE_SECTOR_ALIASES.get(sector_hint.lower())
        if sector is None:
            sector = STOCK_SECTOR_STATIC.get(symbol.upper())

        # Compute all sector scores (useful for the market heatmap tab)
        all_scores: dict[str, SectorScore] = {}
        for s in SECTOR_MAP:
            all_scores[s] = self.compute_sector_score(s, feed_data)

        stock_score = all_scores[sector].score if sector in all_scores else None

        # Data status
        us = feed_data.get("us_markets", {})
        if len(us) >= 5:
            data_status = "fresh"
        elif len(us) > 0:
            data_status = "stale"
        else:
            data_status = "unavailable"

        return USGlobalResult(
            date=date_str,
            sector_scores=all_scores,
            stock_score=stock_score,
            stock_sector=sector,
            data_status=data_status,
            detail={
                "symbol": symbol,
                "resolved_sector": sector,
                "sector_hint_provided": sector_hint,
            },
        )

    @staticmethod
    def mock_feed_data() -> dict:
        """
        Return a deterministic mock feed_data dict for testing without
        a live internet connection.
        """
        def _sig(pct: float) -> dict:
            base = 100.0
            return {
                "close": round(base * (1 + pct / 100), 2),
                "prev_close": base,
                "pct_change": pct,
            }

        return {
            "us_markets": {
                "SP500":    _sig(+0.8),
                "NASDAQ":   _sig(+1.2),
                "DOW":      _sig(+0.5),
                "VIX":      _sig(-3.5),
                "US_10Y":   _sig(+0.4),
                "DXY":      _sig(-0.2),
                "XLK":      _sig(+1.5),
                "XLF":      _sig(+0.6),
                "XLE":      _sig(-0.3),
                "XLV":      _sig(+0.4),
                "XLI":      _sig(+0.7),
                "XLB":      _sig(+0.9),
                "CRUDE_WTI": _sig(-0.8),
                "GOLD":     _sig(+0.3),
                "SILVER":   _sig(+0.5),
                "COPPER":   _sig(+1.1),
                "ALUMINIUM": _sig(+0.6),
                "INFY":     _sig(+1.8),
                "WIT":      _sig(+1.3),
                "HDB":      _sig(+0.9),
                "IBN":      _sig(+1.1),
                "RDY":      _sig(+0.7),
            },
            "asia_markets": {
                "NIKKEI":    _sig(+0.6),
                "HANGSENG":  _sig(-0.4),
                "SHANGHAI":  _sig(+0.2),
                "KOSPI":     _sig(+0.5),
                "GIFT_NIFTY": _sig(+0.3),
                "USDINR":    _sig(-0.1),
            },
        }

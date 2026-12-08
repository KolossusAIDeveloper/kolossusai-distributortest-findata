"""
US Market Data Feed — Phase 1B.

Fetches: S&P 500, Nasdaq, Dow Jones, sector ETFs, VIX, US 10Y yield,
DXY, Crude Oil, Gold, key ADRs (INFY, WIT, HDB, IBN, RDY).

Primary source: Yahoo Finance (yfinance) — free, no key required.
Fallback: Alpha Vantage (requires ALPHA_VANTAGE_KEY env var).
Cache TTL: 4 hours for EOD data, 15 min for intraday.

IMPORTANT: Data is for INTERNAL USE ONLY per Yahoo Finance and Alpha Vantage ToS.
Never redistribute raw vendor data.
"""
from __future__ import annotations

import os
from datetime import date, datetime
from pathlib import Path
from typing import Dict, Optional

from .base_feed import BaseFeed, FeedResult
from .alpha_vantage import AlphaVantageAdapter, AV_US_SYMBOLS

# Symbols to fetch
US_INDICES = {
    "SP500": "^GSPC",
    "NASDAQ": "^IXIC",
    "DOW": "^DJI",
    "VIX": "^VIX",
    "US_10Y": "^TNX",
    "DXY": "DX-Y.NYB",
}

SECTOR_ETFS = {
    "XLK": "XLK",   # Technology
    "XLF": "XLF",   # Financials
    "XLE": "XLE",   # Energy
    "XLV": "XLV",   # Healthcare
    "XLI": "XLI",   # Industrials
    "XLB": "XLB",   # Materials
}

COMMODITIES = {
    "CRUDE_WTI": "CL=F",
    "GOLD": "GC=F",
    "SILVER": "SI=F",
    "COPPER": "HG=F",
    "ALUMINIUM": "ALI=F",
}

# Key ADRs that map to Indian sectors
ADRS = {
    "INFY": "INFY",    # Infosys → IT
    "WIT": "WIT",      # Wipro → IT
    "HDB": "HDB",      # HDFC Bank → Financials
    "IBN": "IBN",      # ICICI Bank → Financials
    "RDY": "RDY",      # Dr. Reddy's → Pharma
}

ALL_SYMBOLS = {**US_INDICES, **SECTOR_ETFS, **COMMODITIES, **ADRS}


class USMarketsFeed(BaseFeed):
    """
    Fetches US market close data via yfinance with Alpha Vantage fallback.
    Designed to run ~2:30 AM IST (after US close).

    Fallback strategy:
      1. yfinance primary — fast, no rate limit for personal use
      2. Alpha Vantage per-symbol — fills gaps for symbols yfinance misses
      3. Alpha Vantage full — if yfinance import fails or returns <25% symbols
    """

    FEED_NAME = "us_markets"
    CACHE_TTL_SECONDS = 4 * 3600   # 4 hours — US data valid until next close

    def __init__(self, cache_dir: Path):
        super().__init__(cache_dir)
        self._av = AlphaVantageAdapter(cache_dir=Path(cache_dir) / "alpha_vantage")

    def _fetch_live(self, as_of: date) -> FeedResult:
        results: Dict = {}
        errors: Dict = {}
        yf_failed = False

        # ── Primary: yfinance ──────────────────────────────────────────────
        try:
            import yfinance as yf
            for key, ticker in ALL_SYMBOLS.items():
                try:
                    t = yf.Ticker(ticker)
                    hist = t.history(period="2d", auto_adjust=True)
                    if hist.empty:
                        errors[key] = "No data from yfinance"
                        continue
                    latest = hist.iloc[-1]
                    prev = hist.iloc[-2] if len(hist) >= 2 else hist.iloc[-1]
                    close = float(latest["Close"])
                    prev_close = float(prev["Close"])
                    chg_pct = ((close - prev_close) / prev_close * 100) if prev_close else 0.0
                    results[key] = {
                        "ticker": ticker,
                        "close": round(close, 4),
                        "prev_close": round(prev_close, 4),
                        "change_pct": round(chg_pct, 4),
                        "volume": int(latest.get("Volume", 0) or 0),
                        "date": hist.index[-1].strftime("%Y-%m-%d"),
                        "source": "yfinance",
                    }
                except Exception as exc:
                    errors[key] = str(exc)
        except ImportError:
            yf_failed = True
            errors["_yfinance"] = "yfinance not installed — using Alpha Vantage"

        # ── Fallback: Alpha Vantage per-symbol (or full if yfinance failed) ─
        if self._av.is_configured:
            symbols_to_fill = (
                list(AV_US_SYMBOLS.keys())
                if yf_failed or len(results) < len(ALL_SYMBOLS) // 4
                else [k for k in errors if k in AV_US_SYMBOLS]
            )
            if symbols_to_fill:
                av_result = self._av.get_us_quotes(as_of=as_of)
                av_quotes = av_result.get("quotes", {})
                for key in symbols_to_fill:
                    if key in av_quotes and key not in results:
                        results[key] = av_quotes[key]
                        errors.pop(key, None)

        success = len(results) > len(ALL_SYMBOLS) // 2

        # Determine dominant source label
        sources = {v.get("source", "unknown") for v in results.values()}
        source_label = "+".join(sorted(sources)) if sources else "none"

        return FeedResult(
            feed_name=self.FEED_NAME,
            success=success,
            data={"quotes": results, "errors": errors,
                  "fetch_count": len(results), "error_count": len(errors)},
            source=source_label,
            error=f"{len(errors)} symbols failed" if errors else None,
        )


class USMarketsMockFeed(BaseFeed):
    """Deterministic mock for offline testing."""

    FEED_NAME = "us_markets"
    CACHE_TTL_SECONDS = 999999

    def _fetch_live(self, as_of: date) -> FeedResult:
        import hashlib
        seed = int(hashlib.md5(as_of.isoformat().encode()).hexdigest(), 16) % 10000
        rng_base = seed / 10000.0  # 0-1

        def _chg(base_pct: float) -> float:
            return round(base_pct + (rng_base - 0.5) * 2, 2)

        results = {
            "SP500":    {"ticker": "^GSPC",    "close": 5750.0,  "prev_close": 5725.0, "change_pct": _chg(0.44),  "volume": 2_800_000_000, "date": as_of.isoformat()},
            "NASDAQ":   {"ticker": "^IXIC",    "close": 18200.0, "prev_close": 18050.0,"change_pct": _chg(0.83),  "volume": 4_200_000_000, "date": as_of.isoformat()},
            "DOW":      {"ticker": "^DJI",     "close": 44500.0, "prev_close": 44300.0,"change_pct": _chg(0.45),  "volume": 320_000_000,   "date": as_of.isoformat()},
            "VIX":      {"ticker": "^VIX",     "close": 16.5,    "prev_close": 17.2,   "change_pct": _chg(-4.07), "volume": 0,             "date": as_of.isoformat()},
            "US_10Y":   {"ticker": "^TNX",     "close": 4.42,    "prev_close": 4.38,   "change_pct": _chg(0.91),  "volume": 0,             "date": as_of.isoformat()},
            "DXY":      {"ticker": "DX-Y.NYB", "close": 104.3,   "prev_close": 104.1,  "change_pct": _chg(0.19),  "volume": 0,             "date": as_of.isoformat()},
            "XLK":      {"ticker": "XLK",      "close": 232.0,   "prev_close": 229.5,  "change_pct": _chg(1.09),  "volume": 5_000_000,     "date": as_of.isoformat()},
            "XLF":      {"ticker": "XLF",      "close": 48.5,    "prev_close": 48.1,   "change_pct": _chg(0.83),  "volume": 20_000_000,    "date": as_of.isoformat()},
            "XLE":      {"ticker": "XLE",      "close": 89.0,    "prev_close": 90.5,   "change_pct": _chg(-1.66), "volume": 12_000_000,    "date": as_of.isoformat()},
            "CRUDE_WTI":{"ticker": "CL=F",     "close": 71.5,    "prev_close": 72.3,   "change_pct": _chg(-1.11), "volume": 500_000,       "date": as_of.isoformat()},
            "GOLD":     {"ticker": "GC=F",     "close": 2380.0,  "prev_close": 2365.0, "change_pct": _chg(0.63),  "volume": 180_000,       "date": as_of.isoformat()},
            "INFY":     {"ticker": "INFY",     "close": 21.5,    "prev_close": 21.2,   "change_pct": _chg(1.42),  "volume": 3_500_000,     "date": as_of.isoformat()},
            "WIT":      {"ticker": "WIT",      "close": 6.8,     "prev_close": 6.75,   "change_pct": _chg(0.74),  "volume": 1_200_000,     "date": as_of.isoformat()},
            "HDB":      {"ticker": "HDB",      "close": 61.5,    "prev_close": 60.9,   "change_pct": _chg(0.99),  "volume": 1_800_000,     "date": as_of.isoformat()},
        }
        return FeedResult(
            feed_name=self.FEED_NAME,
            success=True,
            data={"quotes": results, "errors": {}, "fetch_count": len(results), "error_count": 0},
            source="mock",
        )

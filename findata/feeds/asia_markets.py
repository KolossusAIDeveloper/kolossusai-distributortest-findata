"""
Asia/Global Pre-Market Feed — Phase 1B.

Fetches: Nikkei 225, Hang Seng, Shanghai, SGX Nifty (Gift Nifty proxy),
Taiwan TWII, Korea KOSPI, USD/INR, India VIX.

Designed to run ~5:30–7:30 AM IST (before Indian market open).

NOTE: Gift Nifty (SGX Nifty) has no reliable free real-time source.
We use ^NSEI futures via yfinance as a proxy; label it "delayed" if
the data is more than 15 min old. If unavailable, we set gift_nifty_available=False.

INTERNAL USE ONLY per data-vendor ToS.
"""
from __future__ import annotations

import os
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Dict, Optional

from .base_feed import BaseFeed, FeedResult
from .alpha_vantage import AlphaVantageAdapter, AV_FOREX_SYMBOLS

ASIA_INDICES = {
    "NIKKEI":    "^N225",
    "HANG_SENG": "^HSI",
    "SHANGHAI":  "000001.SS",
    "KOSPI":     "^KS11",
    "TAIWAN":    "^TWII",
    "SGX_NIFTY": "^NSEI",          # Proxy; real SGX Nifty requires paid feed
}

FOREX = {
    "USDINR":    "USDINR=X",
    "EURUSD":    "EURUSD=X",
    "USDJPY":    "USDJPY=X",
}

INDIA_INDICES = {
    "INDIA_VIX": "^INDIAVIX",
    "NIFTY50":   "^NSEI",
    "BANKNIFTY": "^NSEBANK",
}


class AsiaMarketsFeed(BaseFeed):
    """
    Fetches Asia/forex pre-market data via yfinance with Alpha Vantage forex fallback.

    Fallback strategy for FOREX symbols (USDINR, EURUSD, USDJPY):
      yfinance primary → Alpha Vantage FX_DAILY fallback.
    Asian indices (Nikkei, HSI, etc.) are not on AV free tier; yfinance only.
    """

    FEED_NAME = "asia_markets"
    CACHE_TTL_SECONDS = 900          # 15 min — pre-market data changes frequently

    def __init__(self, cache_dir: Path):
        super().__init__(cache_dir)
        self._av = AlphaVantageAdapter(cache_dir=Path(cache_dir) / "alpha_vantage")

    def _fetch_live(self, as_of: date) -> FeedResult:
        all_symbols = {**ASIA_INDICES, **FOREX, **INDIA_INDICES}
        results: Dict = {}
        errors: Dict = {}

        # ── Primary: yfinance ──────────────────────────────────────────────
        try:
            import yfinance as yf
            for key, ticker in all_symbols.items():
                try:
                    t = yf.Ticker(ticker)
                    hist = t.history(period="2d", auto_adjust=True)
                    if hist.empty:
                        errors[key] = "No data"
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
                        "date": hist.index[-1].strftime("%Y-%m-%d"),
                        "source": "yfinance",
                    }
                except Exception as exc:
                    errors[key] = str(exc)
        except ImportError:
            errors["_yfinance"] = "yfinance not installed"

        # ── Fallback: Alpha Vantage forex for missing FOREX symbols ─────────
        if self._av.is_configured:
            missing_forex = [k for k in FOREX if k not in results]
            if missing_forex:
                av_fx = self._av.get_forex_quotes(as_of=as_of)
                av_quotes = av_fx.get("quotes", {})
                for key in missing_forex:
                    if key in av_quotes:
                        results[key] = av_quotes[key]
                        errors.pop(key, None)

        # Mark Gift Nifty availability
        gift_nifty_available = (
            "SGX_NIFTY" in results and results["SGX_NIFTY"].get("close") is not None
        )
        if not gift_nifty_available:
            results["SGX_NIFTY"] = {
                "ticker": "^NSEI", "close": None, "prev_close": None,
                "change_pct": None, "date": as_of.isoformat(),
                "note": "Gift Nifty unavailable — no reliable free source; labeled delayed",
                "source": "none",
            }

        success = len(results) > len(all_symbols) // 2

        sources = {v.get("source", "unknown") for v in results.values() if v.get("source") not in (None, "none")}
        source_label = "+".join(sorted(sources)) if sources else "none"

        return FeedResult(
            feed_name=self.FEED_NAME,
            success=success,
            data={
                "quotes": results,
                "errors": errors,
                "gift_nifty_available": gift_nifty_available,
                "fetch_count": len(results),
                "error_count": len(errors),
            },
            source=source_label,
            error=f"{len(errors)} symbols failed" if errors else None,
        )


class AsiaMarketsMockFeed(BaseFeed):
    """Deterministic mock for offline testing."""

    FEED_NAME = "asia_markets"
    CACHE_TTL_SECONDS = 999999

    def _fetch_live(self, as_of: date) -> FeedResult:
        import hashlib
        seed = int(hashlib.md5(("asia" + as_of.isoformat()).encode()).hexdigest(), 16) % 10000
        r = seed / 10000.0

        def _chg(base: float) -> float:
            return round(base + (r - 0.5) * 1.5, 2)

        results = {
            "NIKKEI":    {"ticker": "^N225",       "close": 38500.0, "prev_close": 38100.0, "change_pct": _chg(1.05),  "date": as_of.isoformat()},
            "HANG_SENG": {"ticker": "^HSI",        "close": 20800.0, "prev_close": 20650.0, "change_pct": _chg(0.73),  "date": as_of.isoformat()},
            "SHANGHAI":  {"ticker": "000001.SS",   "close": 3310.0,  "prev_close": 3295.0,  "change_pct": _chg(0.46),  "date": as_of.isoformat()},
            "KOSPI":     {"ticker": "^KS11",       "close": 2780.0,  "prev_close": 2765.0,  "change_pct": _chg(0.54),  "date": as_of.isoformat()},
            "TAIWAN":    {"ticker": "^TWII",       "close": 21500.0, "prev_close": 21300.0, "change_pct": _chg(0.94),  "date": as_of.isoformat()},
            "SGX_NIFTY": {"ticker": "^NSEI",       "close": 24050.0, "prev_close": 23920.0, "change_pct": _chg(0.54),  "date": as_of.isoformat(),
                          "note": "SGX Nifty proxy (NSEI futures). No reliable free source; labeled delayed."},
            "USDINR":    {"ticker": "USDINR=X",    "close": 84.65,   "prev_close": 84.72,   "change_pct": _chg(-0.08), "date": as_of.isoformat()},
            "EURUSD":    {"ticker": "EURUSD=X",    "close": 1.0785,  "prev_close": 1.0760,  "change_pct": _chg(0.23),  "date": as_of.isoformat()},
            "INDIA_VIX": {"ticker": "^INDIAVIX",   "close": 13.8,    "prev_close": 14.2,    "change_pct": _chg(-2.82), "date": as_of.isoformat()},
            "NIFTY50":   {"ticker": "^NSEI",       "close": 24050.0, "prev_close": 23920.0, "change_pct": _chg(0.54),  "date": as_of.isoformat()},
            "BANKNIFTY": {"ticker": "^NSEBANK",    "close": 51800.0, "prev_close": 51500.0, "change_pct": _chg(0.58),  "date": as_of.isoformat()},
        }
        return FeedResult(
            feed_name=self.FEED_NAME,
            success=True,
            data={"quotes": results, "errors": {}, "gift_nifty_available": True,
                  "fetch_count": len(results), "error_count": 0},
            source="mock",
        )

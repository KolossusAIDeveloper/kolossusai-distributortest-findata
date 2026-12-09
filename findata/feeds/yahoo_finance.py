"""
Yahoo Finance Market Data Feed.

Single entry point for ALL live market figures:
  - Indian indices: Nifty 50, Bank Nifty, Sensex, India VIX, Nifty IT, Nifty Pharma, etc.
  - US markets: S&P 500, Nasdaq, Dow Jones, VIX, US 10Y yield, DXY
  - Commodities: Crude Oil (WTI), Gold, Silver, Copper, Aluminium
  - Forex: USD/INR, EUR/USD, USD/JPY
  - ADRs: INFY, WIT, HDB, IBN, RDY
  - Sector ETFs: XLK, XLF, XLE, XLV, XLI

This is the PRIMARY live data source.
Fallback chain: Yahoo Finance → Alpha Vantage (US/forex only) → stale cache → error state.

Dhan broker adapter is DISABLED until DHAN_CLIENT_ID + DHAN_ACCESS_TOKEN are set.
NSE-BSE API adapter is used as a tertiary fallback if running locally.

INTERNAL USE ONLY — Yahoo Finance ToS prohibits redistribution of raw data.
Cache TTL: 5 minutes during market hours, 60 minutes outside.
"""
from __future__ import annotations

import os
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# ── Symbol maps ───────────────────────────────────────────────────────────────

INDIAN_INDICES: Dict[str, str] = {
    "NIFTY50":      "^NSEI",
    "BANKNIFTY":    "^NSEBANK",
    "SENSEX":       "^BSESN",
    "INDIA_VIX":    "^INDIAVIX",
    "NIFTY_IT":     "^CNXIT",
    "NIFTY_PHARMA": "^CNXPHARMA",
    "NIFTY_AUTO":   "^CNXAUTO",
    "NIFTY_FMCG":   "^CNXFMCG",
    "NIFTY_METAL":  "^CNXMETAL",
    "NIFTY_REALTY": "^CNXREALTY",
    "NIFTY_ENERGY": "^CNXENERGY",
    "NIFTY_INFRA":  "^CNXINFRA",
    "NIFTY_MIDCAP": "^NSEMDCP50",
}

US_INDICES: Dict[str, str] = {
    "SP500":    "^GSPC",
    "NASDAQ":   "^IXIC",
    "DOW":      "^DJI",
    "VIX":      "^VIX",
    "US_10Y":   "^TNX",
    "DXY":      "DX-Y.NYB",
}

COMMODITIES: Dict[str, str] = {
    "CRUDE_WTI": "CL=F",
    "GOLD":      "GC=F",
    "SILVER":    "SI=F",
    "COPPER":    "HG=F",
}

FOREX: Dict[str, str] = {
    "USDINR":  "USDINR=X",
    "EURUSD":  "EURUSD=X",
    "USDJPY":  "USDJPY=X",
    "GBPUSD":  "GBPUSD=X",
}

ADRS: Dict[str, str] = {
    "INFY":  "INFY",
    "WIT":   "WIT",
    "HDB":   "HDB",
    "IBN":   "IBN",
    "RDY":   "RDY",
}

SECTOR_ETFS: Dict[str, str] = {
    "XLK": "XLK",
    "XLF": "XLF",
    "XLE": "XLE",
    "XLV": "XLV",
    "XLI": "XLI",
}

ALL_SYMBOLS: Dict[str, str] = {
    **INDIAN_INDICES,
    **US_INDICES,
    **COMMODITIES,
    **FOREX,
    **ADRS,
    **SECTOR_ETFS,
}

# ── Cache ─────────────────────────────────────────────────────────────────────

_CACHE_DIR = Path(os.environ.get("FINDATA_CACHE_DIR", "data/yahoo_cache"))
_CACHE_FILE = _CACHE_DIR / "market_snapshot.json"
_TTL_MARKET_HOURS = 300    # 5 min during market hours
_TTL_OFF_HOURS = 3600      # 60 min outside market hours

_memory_cache: Dict[str, Any] = {}
_memory_cache_ts: float = 0.0


def _cache_ttl() -> int:
    """Return shorter TTL during IST market hours (09:15–15:30)."""
    now_utc = datetime.now(timezone.utc)
    ist_hour = (now_utc.hour + 5) % 24 + (1 if now_utc.minute >= 30 else 0)
    if 9 <= ist_hour <= 15:
        return _TTL_MARKET_HOURS
    return _TTL_OFF_HOURS


def _load_cache() -> Optional[Dict[str, Any]]:
    """Load from disk cache if not expired."""
    try:
        if _CACHE_FILE.exists():
            data = json.loads(_CACHE_FILE.read_text())
            age = time.time() - data.get("_fetched_at", 0)
            if age < _cache_ttl():
                return data
    except Exception:
        pass
    return None


def _save_cache(data: Dict[str, Any]) -> None:
    try:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
        data["_fetched_at"] = time.time()
        _CACHE_FILE.write_text(json.dumps(data, default=str))
    except Exception as exc:
        logger.warning("Cache write failed: %s", exc)


# ── Core fetch ────────────────────────────────────────────────────────────────

def _fetch_yfinance_batch(tickers: List[str]) -> Dict[str, Dict[str, Any]]:
    """
    Fetch a batch of tickers from Yahoo Finance.
    Returns dict of ticker → {price, change, change_pct, prev_close, volume, timestamp}.
    """
    try:
        import yfinance as yf
        raw = yf.download(
            tickers=tickers,
            period="2d",
            interval="1d",
            auto_adjust=True,
            progress=False,
            threads=True,
        )
        results: Dict[str, Dict[str, Any]] = {}
        now_str = datetime.now(timezone.utc).isoformat()

        if raw.empty:
            return results

        # yfinance returns MultiIndex columns when multiple tickers
        import pandas as pd
        for ticker in tickers:
            try:
                if len(tickers) == 1:
                    df = raw
                else:
                    # MultiIndex: (Price, Ticker)
                    df = raw.xs(ticker, axis=1, level=1) if isinstance(raw.columns, pd.MultiIndex) else raw

                if df.empty or len(df) < 1:
                    continue

                latest = df.iloc[-1]
                prev = df.iloc[-2] if len(df) >= 2 else df.iloc[-1]

                close = float(latest.get("Close", latest.get("close", 0)) or 0)
                prev_close = float(prev.get("Close", prev.get("close", close)) or close)
                change = round(close - prev_close, 4)
                change_pct = round((change / prev_close * 100) if prev_close else 0, 2)
                volume = int(latest.get("Volume", latest.get("volume", 0)) or 0)

                results[ticker] = {
                    "price": close,
                    "change": change,
                    "change_pct": change_pct,
                    "prev_close": prev_close,
                    "volume": volume,
                    "timestamp": now_str,
                    "source": "yahoo_finance",
                    "stale": False,
                    "valid": close > 0,
                }
            except Exception as exc:
                logger.debug("Ticker %s parse error: %s", ticker, exc)

        return results
    except ImportError:
        logger.error("yfinance not installed — pip install yfinance")
        return {}
    except Exception as exc:
        logger.error("yfinance batch fetch failed: %s", exc)
        return {}


def _fetch_yfinance_single(ticker: str) -> Optional[Dict[str, Any]]:
    """Fetch a single ticker with fast_info fallback."""
    try:
        import yfinance as yf
        t = yf.Ticker(ticker)
        info = t.fast_info
        price = getattr(info, "last_price", None) or getattr(info, "regularMarketPrice", None)
        prev_close = getattr(info, "previous_close", None) or getattr(info, "regularMarketPreviousClose", None)
        if price and price > 0:
            change = round(price - (prev_close or price), 4)
            change_pct = round((change / prev_close * 100) if prev_close else 0, 2)
            return {
                "price": float(price),
                "change": change,
                "change_pct": change_pct,
                "prev_close": float(prev_close or price),
                "volume": int(getattr(info, "three_month_average_volume", 0) or 0),
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "source": "yahoo_finance",
                "stale": False,
                "valid": True,
            }
    except Exception as exc:
        logger.debug("Single fetch %s failed: %s", ticker, exc)
    return None


# ── Alpha Vantage gap-fill ────────────────────────────────────────────────────

def _av_gap_fill(missing_keys: List[str], key_to_ticker: Dict[str, str]) -> Dict[str, Dict[str, Any]]:
    """
    Use Alpha Vantage to fill specific symbols yfinance missed.
    Only US indices, forex, and ADRs are on the AV free tier.
    Requires ALPHA_VANTAGE_KEY env var.
    """
    av_key = os.environ.get("ALPHA_VANTAGE_KEY", "")
    if not av_key or not missing_keys:
        return {}
    try:
        from findata.feeds.alpha_vantage import AlphaVantageAdapter
        av = AlphaVantageAdapter(api_key=av_key)
        results = {}
        for key in missing_keys:
            ticker = key_to_ticker.get(key, "")
            if not ticker:
                continue
            try:
                # Try as equity first, then forex
                if "=" in ticker:
                    quote = av.get_forex_rate(ticker.replace("=X", "").replace("USDINR", "INR"))
                else:
                    quote = av.get_quote(ticker)
                if quote and quote.get("price", 0) > 0:
                    results[key] = {**quote, "source": "alpha_vantage", "stale": False, "valid": True}
            except Exception:
                pass
        return results
    except ImportError:
        return {}


# ── Public API ────────────────────────────────────────────────────────────────

def get_market_snapshot(force_refresh: bool = False) -> Dict[str, Any]:
    """
    Return a full market snapshot with all categories.
    Served from memory cache → disk cache → live Yahoo Finance fetch.

    Returns dict with keys:
      indian_indices, us_indices, commodities, forex, adrs, sector_etfs,
      last_updated, data_status, source
    """
    global _memory_cache, _memory_cache_ts

    # 1. Memory cache
    if not force_refresh and _memory_cache and (time.time() - _memory_cache_ts) < _cache_ttl():
        return {**_memory_cache, "data_status": "fresh", "from_cache": "memory"}

    # 2. Disk cache
    if not force_refresh:
        cached = _load_cache()
        if cached:
            age_s = int(time.time() - cached.get("_fetched_at", 0))
            cached["data_status"] = "fresh" if age_s < _TTL_MARKET_HOURS else "delayed"
            cached["from_cache"] = "disk"
            _memory_cache = cached
            _memory_cache_ts = time.time()
            return cached

    # 3. Live fetch from Yahoo Finance
    logger.info("Fetching live market data from Yahoo Finance...")
    all_tickers = list(ALL_SYMBOLS.values())
    raw = _fetch_yfinance_batch(all_tickers)

    # 4. Gap-fill with Alpha Vantage for any missing symbols
    ticker_to_key = {v: k for k, v in ALL_SYMBOLS.items()}
    missing_keys = [k for k, v in ALL_SYMBOLS.items() if v not in raw or not raw[v].get("valid")]
    if missing_keys:
        av_results = _av_gap_fill(missing_keys, ALL_SYMBOLS)
        for key, data in av_results.items():
            ticker = ALL_SYMBOLS[key]
            raw[ticker] = data

    def _extract(symbol_map: Dict[str, str]) -> Dict[str, Dict[str, Any]]:
        out = {}
        for key, ticker in symbol_map.items():
            if ticker in raw and raw[ticker].get("valid"):
                out[key] = raw[ticker]
            else:
                # Try single fetch as last resort
                single = _fetch_yfinance_single(ticker)
                if single:
                    out[key] = single
                else:
                    out[key] = {
                        "price": None, "change": None, "change_pct": None,
                        "prev_close": None, "volume": 0,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "source": "unavailable", "stale": True, "valid": False,
                    }
        return out

    snapshot = {
        "indian_indices": _extract(INDIAN_INDICES),
        "us_indices":     _extract(US_INDICES),
        "commodities":    _extract(COMMODITIES),
        "forex":          _extract(FOREX),
        "adrs":           _extract(ADRS),
        "sector_etfs":    _extract(SECTOR_ETFS),
        "last_updated":   datetime.now(timezone.utc).isoformat(),
        "data_status":    "fresh",
        "source":         "yahoo_finance",
        "from_cache":     "live",
        "dhan_status":    "disabled_pending_credentials",
    }

    _save_cache(snapshot)
    _memory_cache = snapshot
    _memory_cache_ts = time.time()
    logger.info("Market snapshot fetched: %d symbols", len(raw))
    return snapshot


def get_indian_indices() -> Dict[str, Dict[str, Any]]:
    """Convenience: return only Indian index data."""
    return get_market_snapshot().get("indian_indices", {})


def get_nifty_banknifty() -> Tuple[Optional[float], Optional[float]]:
    """Return (Nifty50 price, BankNifty price) — fast path used by home snapshot."""
    indices = get_indian_indices()
    nifty = indices.get("NIFTY50", {}).get("price")
    banknifty = indices.get("BANKNIFTY", {}).get("price")
    return nifty, banknifty


def get_vix() -> Optional[float]:
    """Return India VIX."""
    return get_indian_indices().get("INDIA_VIX", {}).get("price")


def clear_cache() -> None:
    """Force-clear both memory and disk cache."""
    global _memory_cache, _memory_cache_ts
    _memory_cache = {}
    _memory_cache_ts = 0.0
    try:
        if _CACHE_FILE.exists():
            _CACHE_FILE.unlink()
    except Exception:
        pass
    logger.info("Yahoo Finance cache cleared")

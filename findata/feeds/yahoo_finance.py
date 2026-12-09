"""
Yahoo Finance Market Data Feed.

Uses the Yahoo Finance chart API directly (requests + HTTP) instead of the
yfinance library, which is rate-limited / blocked on cloud server IPs.

Fallback chain: Yahoo Finance chart API → Alpha Vantage (US/forex) → stale cache → error state.

INTERNAL USE ONLY — Yahoo Finance ToS prohibits redistribution of raw data.
Cache TTL: 5 minutes during market hours, 60 minutes outside.
"""
from __future__ import annotations

import os
import json
import logging
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

logger = logging.getLogger(__name__)

_SESSION = requests.Session()
_SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json",
    "Accept-Language": "en-US,en;q=0.9",
})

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
    "USDINR":  "INR=X",
    "EURUSD":  "EURUSD=X",
    "USDJPY":  "JPY=X",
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
    now_utc = datetime.now(timezone.utc)
    ist_hour = (now_utc.hour + 5) % 24 + (1 if now_utc.minute >= 30 else 0)
    if 9 <= ist_hour <= 15:
        return _TTL_MARKET_HOURS
    return _TTL_OFF_HOURS


def _load_cache() -> Optional[Dict[str, Any]]:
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
        tmp = _CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, default=str))
        tmp.replace(_CACHE_FILE)
    except Exception as exc:
        logger.warning("Cache write failed: %s", exc)


# ── Core fetch — direct Yahoo Finance chart API ───────────────────────────────

_YF_BASE = "https://query1.finance.yahoo.com/v8/finance/chart/"
_YF_BASE2 = "https://query2.finance.yahoo.com/v8/finance/chart/"


def _fetch_one(ticker: str) -> Optional[Dict[str, Any]]:
    """Fetch a single ticker via the Yahoo Finance chart API."""
    encoded = urllib.parse.quote(ticker, safe="")
    now_str = datetime.now(timezone.utc).isoformat()
    for base in (_YF_BASE, _YF_BASE2):
        try:
            url = f"{base}{encoded}?interval=1d&range=5d"
            r = _SESSION.get(url, timeout=10)
            if r.status_code != 200:
                continue
            data = r.json()
            result = (data.get("chart", {}).get("result") or [None])[0]
            if not result:
                continue
            meta = result.get("meta", {})
            price = (
                meta.get("regularMarketPrice")
                or meta.get("currentPrice")
                or meta.get("previousClose")
            )
            prev_close = meta.get("chartPreviousClose") or meta.get("previousClose") or price
            if not price or float(price) <= 0:
                continue
            price = float(price)
            prev_close = float(prev_close or price)
            change = round(price - prev_close, 4)
            change_pct = round((change / prev_close * 100) if prev_close else 0, 2)
            # Try to get change_pct directly from meta if available
            meta_chg_pct = meta.get("regularMarketChangePercent")
            if meta_chg_pct is not None:
                change_pct = round(float(meta_chg_pct), 2)
                change = round(price - prev_close, 4)
            volume = int(meta.get("regularMarketVolume") or 0)
            return {
                "price": price,
                "change": change,
                "change_pct": change_pct,
                "prev_close": prev_close,
                "volume": volume,
                "timestamp": now_str,
                "source": "yahoo_finance_api",
                "stale": False,
                "valid": True,
            }
        except Exception as exc:
            logger.debug("fetch_one %s via %s: %s", ticker, base, exc)
    return None


def _fetch_batch(symbol_map: Dict[str, str]) -> Dict[str, Dict[str, Any]]:
    """Fetch all tickers in a symbol map, one at a time with short delay."""
    results: Dict[str, Dict[str, Any]] = {}
    tickers = list(symbol_map.values())
    keys = list(symbol_map.keys())
    for key, ticker in zip(keys, tickers):
        data = _fetch_one(ticker)
        if data:
            results[key] = data
        else:
            results[key] = {
                "price": None, "change": None, "change_pct": None,
                "prev_close": None, "volume": 0,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "source": "unavailable", "stale": True, "valid": False,
            }
        time.sleep(0.05)   # 50 ms between calls — polite rate
    return results


# ── Alpha Vantage gap-fill ────────────────────────────────────────────────────

def _av_gap_fill(missing_keys: List[str], key_to_ticker: Dict[str, str]) -> Dict[str, Dict[str, Any]]:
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
                if "=X" in ticker or "=F" in ticker:
                    quote = av.get_forex_rate(ticker.replace("=X", "").replace("INR", "INR"))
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
    Return a full market snapshot.
    Chain: memory cache → disk cache → live Yahoo Finance chart API → AV gap-fill.
    """
    global _memory_cache, _memory_cache_ts

    if not force_refresh and _memory_cache and (time.time() - _memory_cache_ts) < _cache_ttl():
        return {**_memory_cache, "data_status": "fresh", "from_cache": "memory"}

    if not force_refresh:
        cached = _load_cache()
        if cached:
            age_s = int(time.time() - cached.get("_fetched_at", 0))
            cached["data_status"] = "fresh" if age_s < _TTL_MARKET_HOURS else "delayed"
            cached["from_cache"] = "disk"
            _memory_cache = cached
            _memory_cache_ts = time.time()
            return cached

    logger.info("Fetching live market data via Yahoo Finance chart API...")

    indian   = _fetch_batch(INDIAN_INDICES)
    us       = _fetch_batch(US_INDICES)
    commod   = _fetch_batch(COMMODITIES)
    forex    = _fetch_batch(FOREX)
    adrs     = _fetch_batch(ADRS)
    etfs     = _fetch_batch(SECTOR_ETFS)

    # AV gap-fill for any invalid symbols
    all_results = {**indian, **us, **commod, **forex, **adrs, **etfs}
    missing = [k for k, v in all_results.items() if not v.get("valid")]
    if missing:
        av_fill = _av_gap_fill(missing, ALL_SYMBOLS)
        for key, data in av_fill.items():
            if key in indian:   indian[key] = data
            elif key in us:     us[key] = data
            elif key in commod: commod[key] = data
            elif key in forex:  forex[key] = data
            elif key in adrs:   adrs[key] = data
            elif key in etfs:   etfs[key] = data

    valid_count = sum(1 for v in all_results.values() if v.get("valid"))
    snapshot = {
        "indian_indices": indian,
        "us_indices":     us,
        "commodities":    commod,
        "forex":          forex,
        "adrs":           adrs,
        "sector_etfs":    etfs,
        "last_updated":   datetime.now(timezone.utc).isoformat(),
        "data_status":    "fresh" if valid_count > len(ALL_SYMBOLS) // 2 else "stale",
        "source":         "yahoo_finance_api",
        "from_cache":     "live",
        "valid_symbols":  valid_count,
        "total_symbols":  len(ALL_SYMBOLS),
        "dhan_status":    "disabled_pending_credentials",
    }

    _save_cache(snapshot)
    _memory_cache = snapshot
    _memory_cache_ts = time.time()
    logger.info("Market snapshot fetched: %d/%d symbols valid", valid_count, len(ALL_SYMBOLS))
    return snapshot


def get_indian_indices() -> Dict[str, Dict[str, Any]]:
    return get_market_snapshot().get("indian_indices", {})


def get_nifty_banknifty() -> Tuple[Optional[float], Optional[float]]:
    indices = get_indian_indices()
    nifty = indices.get("NIFTY50", {}).get("price")
    banknifty = indices.get("BANKNIFTY", {}).get("price")
    return nifty, banknifty


def get_vix() -> Optional[float]:
    return get_indian_indices().get("INDIA_VIX", {}).get("price")


def clear_cache() -> None:
    global _memory_cache, _memory_cache_ts
    _memory_cache = {}
    _memory_cache_ts = 0.0
    try:
        if _CACHE_FILE.exists():
            _CACHE_FILE.unlink()
    except Exception:
        pass
    logger.info("Yahoo Finance cache cleared")

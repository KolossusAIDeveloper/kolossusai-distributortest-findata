"""
Alpha Vantage Adapter — Phase 1B extension.

Provides a drop-in fallback for USMarketsFeed and AsiaMarketsFeed when
yfinance is rate-limited or unavailable.

Supported endpoints used here (all free-tier):
  - GLOBAL_QUOTE          → single symbol quote (open/high/low/close/volume/change%)
  - FX_DAILY              → forex daily (USDINR, EURUSD, USDJPY)
  - TIME_SERIES_DAILY     → equity/index OHLCV daily

Free tier limits: 25 requests/day, 5 req/min.
The adapter enforces a 12-second delay between calls to stay within 5 req/min.
All results are cached to local JSON files; subsequent calls within TTL skip the API.

INTERNAL USE ONLY — Alpha Vantage ToS forbids redistribution of raw data.
API key is read from env var ALPHA_VANTAGE_KEY; adapter is a no-op stub without it.
"""
from __future__ import annotations

import json
import os
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import requests

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
BASE_URL = "https://www.alphavantage.co/query"
RATE_LIMIT_DELAY = 12.5          # seconds between calls to stay under 5/min
DAILY_REQUEST_CAP = 25           # free tier
CACHE_TTL_SECONDS = 4 * 3600    # 4 hours — matches USMarketsFeed

# Alpha Vantage symbol map for US indices / sector ETFs / commodities / ADRs
AV_US_SYMBOLS: Dict[str, Tuple[str, str]] = {
    # key → (av_symbol, function)
    "SP500":     ("SPY",   "GLOBAL_QUOTE"),   # S&P 500 proxy via SPY ETF
    "NASDAQ":    ("QQQ",   "GLOBAL_QUOTE"),   # Nasdaq proxy via QQQ
    "DOW":       ("DIA",   "GLOBAL_QUOTE"),   # Dow proxy via DIA
    "VIX":       ("VXX",   "GLOBAL_QUOTE"),   # VIX proxy via VXX (not perfect)
    "XLK":       ("XLK",   "GLOBAL_QUOTE"),
    "XLF":       ("XLF",   "GLOBAL_QUOTE"),
    "XLE":       ("XLE",   "GLOBAL_QUOTE"),
    "XLV":       ("XLV",   "GLOBAL_QUOTE"),
    "XLI":       ("XLI",   "GLOBAL_QUOTE"),
    "XLB":       ("XLB",   "GLOBAL_QUOTE"),
    "CRUDE_WTI": ("USO",   "GLOBAL_QUOTE"),   # crude proxy via USO ETF
    "GOLD":      ("GLD",   "GLOBAL_QUOTE"),   # gold proxy via GLD
    "SILVER":    ("SLV",   "GLOBAL_QUOTE"),
    "INFY":      ("INFY",  "GLOBAL_QUOTE"),
    "WIT":       ("WIT",   "GLOBAL_QUOTE"),
    "HDB":       ("HDB",   "GLOBAL_QUOTE"),
    "IBN":       ("IBN",   "GLOBAL_QUOTE"),
    "RDY":       ("RDY",   "GLOBAL_QUOTE"),
}

AV_FOREX_SYMBOLS: Dict[str, Tuple[str, str]] = {
    # key → (from_currency, to_currency)
    "USDINR":  ("USD", "INR"),
    "EURUSD":  ("EUR", "USD"),
    "USDJPY":  ("USD", "JPY"),
}

# Limitation notes shown in the UI
AV_LIMITATIONS = {
    "US_10Y":    "Not available on Alpha Vantage free tier (use yfinance ^TNX)",
    "DXY":       "Not available on Alpha Vantage free tier (use yfinance DX-Y.NYB)",
    "COPPER":    "Not available on Alpha Vantage free tier",
    "ALUMINIUM": "Not available on Alpha Vantage free tier",
    "NIKKEI":    "Not available on Alpha Vantage free tier (use yfinance ^N225)",
    "HANG_SENG": "Not available on Alpha Vantage free tier (use yfinance ^HSI)",
    "SHANGHAI":  "Not available on Alpha Vantage free tier (use yfinance 000001.SS)",
    "KOSPI":     "Not available on Alpha Vantage free tier (use yfinance ^KS11)",
    "TAIWAN":    "Not available on Alpha Vantage free tier (use yfinance ^TWII)",
    "SGX_NIFTY": "Not available on Alpha Vantage free tier (use yfinance ^NSEI)",
    "INDIA_VIX": "Not available on Alpha Vantage free tier (use yfinance ^INDIAVIX)",
    "NIFTY50":   "Not available on Alpha Vantage free tier (use yfinance ^NSEI)",
    "BANKNIFTY": "Not available on Alpha Vantage free tier (use yfinance ^NSEBANK)",
}


class AlphaVantageAdapter:
    """
    Thin wrapper around Alpha Vantage REST API.

    Usage:
        av = AlphaVantageAdapter(cache_dir=Path("data/cache/alpha_vantage"))
        result = av.get_us_quotes()     # returns dict of key → quote dict
        result = av.get_forex_quotes()  # returns dict of key → quote dict
        result = av.get_quote("INFY")   # single symbol
    """

    def __init__(self, cache_dir: Path):
        self.cache_dir = Path(cache_dir)
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            import tempfile
            self.cache_dir = Path(tempfile.gettempdir()) / "findata_av_cache"
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        # Use env var first; fall back to the free-tier key only if env var is explicitly absent
        _env_key = os.environ.get("ALPHA_VANTAGE_KEY", "").strip()
        _default_key = "A4QHBD0U1QU4053H"
        self.api_key: Optional[str] = _env_key or _default_key or None
        self._using_default_key: bool = not bool(_env_key)
        self._request_count_file = self.cache_dir / "daily_request_count.json"
        self._last_request_ts: float = 0.0

    # ── Public API ──────────────────────────────────────────────────────────

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def get_us_quotes(self, as_of: Optional[date] = None) -> Dict[str, Any]:
        """Fetch all US equity/ETF quotes. Returns {key: quote_dict}."""
        if not self.is_configured:
            return self._stub_result("ALPHA_VANTAGE_KEY not set")

        results: Dict[str, Any] = {}
        errors: Dict[str, str] = {}

        for key, (av_symbol, func) in AV_US_SYMBOLS.items():
            quote, err = self._fetch_global_quote(av_symbol, as_of=as_of)
            if err:
                errors[key] = err
            else:
                results[key] = quote

        for key, note in AV_LIMITATIONS.items():
            if key not in results and key not in errors:
                errors[key] = note

        return {
            "quotes": results,
            "errors": errors,
            "fetch_count": len(results),
            "error_count": len(errors),
            "source": "alpha_vantage",
        }

    def get_forex_quotes(self, as_of: Optional[date] = None) -> Dict[str, Any]:
        """Fetch USD/INR, EUR/USD, USD/JPY via FX_DAILY."""
        if not self.is_configured:
            return self._stub_result("ALPHA_VANTAGE_KEY not set")

        results: Dict[str, Any] = {}
        errors: Dict[str, str] = {}

        for key, (from_ccy, to_ccy) in AV_FOREX_SYMBOLS.items():
            quote, err = self._fetch_fx_daily(from_ccy, to_ccy, as_of=as_of)
            if err:
                errors[key] = err
            else:
                results[key] = quote

        return {
            "quotes": results,
            "errors": errors,
            "fetch_count": len(results),
            "error_count": len(errors),
            "source": "alpha_vantage",
        }

    def get_quote(self, symbol: str, as_of: Optional[date] = None) -> Tuple[Optional[Dict], Optional[str]]:
        """Fetch a single GLOBAL_QUOTE for any symbol. Returns (quote, error)."""
        if not self.is_configured:
            return None, "ALPHA_VANTAGE_KEY not set"
        return self._fetch_global_quote(symbol, as_of=as_of)

    def daily_requests_remaining(self) -> int:
        """Estimate remaining free-tier requests today."""
        counts = self._load_request_counts()
        today = date.today().isoformat()
        used = counts.get(today, 0)
        return max(0, DAILY_REQUEST_CAP - used)

    # ── Internal fetch helpers ───────────────────────────────────────────────

    def _fetch_global_quote(
        self, symbol: str, as_of: Optional[date] = None
    ) -> Tuple[Optional[Dict], Optional[str]]:
        cache_key = f"gq_{symbol}"
        cached = self._load_cache(cache_key)
        if cached is not None:
            return cached, None

        params = {
            "function": "GLOBAL_QUOTE",
            "symbol": symbol,
            "apikey": self.api_key,
        }
        raw, err = self._call_api(params)
        if err:
            return None, err

        gq = raw.get("Global Quote", {})
        if not gq or not gq.get("05. price"):
            # Rate limited or empty
            note = raw.get("Note") or raw.get("Information") or "Empty response"
            return None, f"Alpha Vantage: {note}"

        try:
            close = float(gq["05. price"])
            prev_close = float(gq["08. previous close"])
            chg_pct = float(gq["10. change percent"].replace("%", ""))
            volume = int(gq.get("06. volume", 0) or 0)
            trade_date = gq.get("07. latest trading day", "")
        except (KeyError, ValueError) as exc:
            return None, f"Parse error: {exc}"

        quote = {
            "ticker": symbol,
            "close": round(close, 4),
            "prev_close": round(prev_close, 4),
            "change_pct": round(chg_pct, 4),
            "volume": volume,
            "date": trade_date,
            "source": "alpha_vantage",
        }
        self._save_cache(cache_key, quote)
        return quote, None

    def _fetch_fx_daily(
        self, from_ccy: str, to_ccy: str, as_of: Optional[date] = None
    ) -> Tuple[Optional[Dict], Optional[str]]:
        cache_key = f"fx_{from_ccy}{to_ccy}"
        cached = self._load_cache(cache_key)
        if cached is not None:
            return cached, None

        params = {
            "function": "FX_DAILY",
            "from_symbol": from_ccy,
            "to_symbol": to_ccy,
            "outputsize": "compact",
            "apikey": self.api_key,
        }
        raw, err = self._call_api(params)
        if err:
            return None, err

        ts_key = "Time Series FX (Daily)"
        ts = raw.get(ts_key, {})
        if not ts:
            note = raw.get("Note") or raw.get("Information") or "Empty response"
            return None, f"Alpha Vantage FX: {note}"

        dates = sorted(ts.keys(), reverse=True)
        if len(dates) < 1:
            return None, "No FX data rows"

        latest_date = dates[0]
        prev_date = dates[1] if len(dates) >= 2 else latest_date

        try:
            close = float(ts[latest_date]["4. close"])
            prev_close = float(ts[prev_date]["4. close"])
            chg_pct = ((close - prev_close) / prev_close * 100) if prev_close else 0.0
        except (KeyError, ValueError) as exc:
            return None, f"FX parse error: {exc}"

        pair = f"{from_ccy}/{to_ccy}"
        quote = {
            "ticker": pair,
            "close": round(close, 6),
            "prev_close": round(prev_close, 6),
            "change_pct": round(chg_pct, 4),
            "volume": 0,
            "date": latest_date,
            "source": "alpha_vantage",
        }
        self._save_cache(cache_key, quote)
        return quote, None

    def _call_api(self, params: Dict) -> Tuple[Optional[Dict], Optional[str]]:
        """Rate-limited HTTP call with daily cap check."""
        if self.daily_requests_remaining() <= 0:
            return None, "Alpha Vantage daily request cap (25) reached"

        # Enforce 12.5 s between calls (5 req/min limit)
        elapsed = time.time() - self._last_request_ts
        if elapsed < RATE_LIMIT_DELAY:
            time.sleep(RATE_LIMIT_DELAY - elapsed)

        try:
            resp = requests.get(BASE_URL, params=params, timeout=15)
            resp.raise_for_status()
            self._last_request_ts = time.time()
            self._increment_request_count()
            return resp.json(), None
        except requests.RequestException as exc:
            return None, f"HTTP error: {exc}"
        except ValueError as exc:
            return None, f"JSON parse error: {exc}"

    # ── Cache helpers ────────────────────────────────────────────────────────

    def _cache_path(self, key: str) -> Path:
        safe = key.replace("/", "_").replace("^", "")
        return self.cache_dir / f"{safe}_{date.today().isoformat()}.json"

    def _load_cache(self, key: str) -> Optional[Dict]:
        path = self._cache_path(key)
        if not path.exists():
            return None
        age = time.time() - path.stat().st_mtime
        if age > CACHE_TTL_SECONDS:
            return None
        try:
            return json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            return None

    def _save_cache(self, key: str, data: Dict) -> None:
        path = self._cache_path(key)
        try:
            path.write_text(json.dumps(data, indent=2))
        except OSError:
            pass

    # ── Request count tracking ───────────────────────────────────────────────

    def _load_request_counts(self) -> Dict[str, int]:
        if not self._request_count_file.exists():
            return {}
        try:
            return json.loads(self._request_count_file.read_text())
        except (json.JSONDecodeError, OSError):
            return {}

    def _increment_request_count(self) -> None:
        counts = self._load_request_counts()
        today = date.today().isoformat()
        counts[today] = counts.get(today, 0) + 1
        # Prune old dates
        counts = {k: v for k, v in counts.items() if k >= today}
        try:
            self._request_count_file.write_text(json.dumps(counts))
        except OSError:
            pass

    # ── Stub ─────────────────────────────────────────────────────────────────

    def _stub_result(self, reason: str) -> Dict[str, Any]:
        return {
            "quotes": {},
            "errors": {"_all": reason},
            "fetch_count": 0,
            "error_count": 1,
            "source": "alpha_vantage_stub",
            "stub_reason": reason,
        }

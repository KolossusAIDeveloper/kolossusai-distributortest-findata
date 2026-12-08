"""
NSE-BSE API Adapter — Phase 1B+ fallback.

Wraps the nse-bse-api Node.js service (running at NSE_BSE_API_URL, default
http://localhost:3100) as a Python feed adapter.

Fallback chain (for any feed that calls this adapter):
  primary (yfinance / Dhan / Alpha Vantage)
    → nse_bse_api (this module)
      → last-resort stub / stale cache

Usage:
  from findata.feeds.nse_bse_api import NseBseApiAdapter
  adapter = NseBseApiAdapter()
  quote = adapter.get_quote("RELIANCE")

The service must be running; set NSE_BSE_API_URL to override the default.
If the service is unreachable the adapter returns stale=True / ok=False
without raising, so callers can keep their existing fallback logic.

INTERNAL USE ONLY — per nse-bse-api MIT licence and NSE/BSE data policies.
Never redistribute raw data externally.
"""
from __future__ import annotations

import os
import time
import logging
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
import json
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────
_DEFAULT_BASE_URL = "http://localhost:3100"
_TIMEOUT = int(os.environ.get("NSE_BSE_API_TIMEOUT", "10"))
_CACHE_DIR = Path(os.environ.get("FINDATA_CACHE_DIR", "data/nse_bse_api_cache"))

# BSE scripcode map for common NSE symbols (extend as needed)
NSE_TO_BSE_SCRIPCODE: Dict[str, str] = {
    "RELIANCE": "500325",
    "TCS": "532540",
    "INFY": "500209",
    "HDFCBANK": "500180",
    "ICICIBANK": "532174",
    "HINDUNILVR": "500696",
    "SBIN": "500112",
    "BHARTIARTL": "532454",
    "KOTAKBANK": "500247",
    "WIPRO": "507685",
    "AXISBANK": "532215",
    "BAJFINANCE": "500034",
    "MARUTI": "532500",
    "SUNPHARMA": "524715",
    "TITAN": "500114",
    "NESTLEIND": "500790",
    "ULTRACEMCO": "532538",
    "POWERGRID": "532898",
    "NTPC": "532555",
    "ONGC": "500312",
    "TECHM": "532755",
    "HCLTECH": "532281",
    "LT": "500510",
    "ADANIPORTS": "532921",
    "ASIANPAINT": "500820",
}


def _make_session() -> requests.Session:
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=0.5,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session


def _empty_result(error: str, source: str = "nse_bse_api") -> Dict[str, Any]:
    return {"ok": False, "stale": True, "source": source, "error": error, "data": None}


class NseBseApiAdapter:
    """
    Python client for the nse-bse-service Express bridge.

    All methods return a dict:
      { ok: bool, data: Any | None, stale: bool, source: str, error: str | None }

    stale=True means data is unreliable; callers should fall through to their
    next fallback rather than using the data.
    """

    def __init__(self, base_url: Optional[str] = None):
        self.base_url = (base_url or os.environ.get("NSE_BSE_API_URL", _DEFAULT_BASE_URL)).rstrip("/")
        self._session = _make_session()
        self._cache_dir = _CACHE_DIR
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        self._available: Optional[bool] = None  # None = not yet checked

    # ── Internal ──────────────────────────────────────────────────────────────

    def _get(self, path: str, params: Optional[Dict] = None, cache_ttl_s: int = 0) -> Dict[str, Any]:
        """GET the service endpoint. Returns normalised result dict."""
        url = f"{self.base_url}{path}"
        cache_key = None

        if cache_ttl_s > 0:
            safe_params = "_".join(f"{k}{v}" for k, v in sorted((params or {}).items()))
            cache_key = self._cache_dir / f"{path.replace('/', '_')}_{safe_params}.json"
            if cache_key.exists():
                age = time.time() - cache_key.stat().st_mtime
                if age < cache_ttl_s:
                    try:
                        return json.loads(cache_key.read_text())
                    except Exception:
                        pass

        try:
            resp = self._session.get(url, params=params, timeout=_TIMEOUT)
            resp.raise_for_status()
            payload = resp.json()
            result = {
                "ok": payload.get("ok", True),
                "data": payload.get("data"),
                "stale": not payload.get("ok", True),
                "source": "nse_bse_api",
                "error": payload.get("error"),
                "ts": payload.get("ts"),
            }
            self._available = True
        except requests.exceptions.ConnectionError:
            self._available = False
            return _empty_result(f"nse-bse-service not reachable at {self.base_url}")
        except requests.exceptions.Timeout:
            return _empty_result(f"nse-bse-service timeout after {_TIMEOUT}s")
        except requests.exceptions.HTTPError as e:
            return _empty_result(f"HTTP {e.response.status_code}: {e.response.text[:200]}")
        except Exception as e:
            return _empty_result(str(e))

        if cache_key and result["ok"]:
            try:
                cache_key.write_text(json.dumps(result))
            except Exception:
                pass

        return result

    def is_available(self) -> bool:
        """Quick health check — returns True if service is reachable."""
        try:
            resp = self._session.get(f"{self.base_url}/health", timeout=3)
            self._available = resp.status_code == 200
        except Exception:
            self._available = False
        return bool(self._available)

    # ── NSE methods ───────────────────────────────────────────────────────────

    def get_quote(self, symbol: str) -> Dict[str, Any]:
        """Get NSE equity quote for a symbol (e.g. 'RELIANCE')."""
        return self._get("/nse/quote", {"symbol": symbol.upper()}, cache_ttl_s=60)

    def get_market_status(self) -> Dict[str, Any]:
        """Get NSE market open/closed status."""
        return self._get("/nse/market_status", cache_ttl_s=120)

    def get_preopen(self, key: str = "NIFTY") -> Dict[str, Any]:
        """
        Get NSE pre-open session data.
        key: 'NIFTY', 'BANKNIFTY', 'FO', 'SME', or a symbol.
        Returns IEP and other pre-open fields per security.
        """
        return self._get("/nse/preopen", {"key": key}, cache_ttl_s=30)

    def get_option_chain(self, symbol: str = "NIFTY") -> Dict[str, Any]:
        """Get NSE option chain for index or stock."""
        return self._get("/nse/option_chain", {"symbol": symbol.upper()}, cache_ttl_s=120)

    def get_historical(
        self,
        symbol: str,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """Get NSE historical equity data."""
        from_d = from_date or (date.today() - timedelta(days=30))
        to_d = to_date or date.today()
        return self._get(
            "/nse/historical",
            {"symbol": symbol.upper(), "from": str(from_d), "to": str(to_d)},
            cache_ttl_s=3600,
        )

    def get_announcements(self, symbol: Optional[str] = None) -> Dict[str, Any]:
        """Get NSE corporate announcements."""
        params = {"symbol": symbol.upper()} if symbol else {}
        return self._get("/nse/announcements", params, cache_ttl_s=300)

    def get_corporate_actions(
        self,
        symbol: Optional[str] = None,
        from_date: Optional[date] = None,
        to_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """Get NSE corporate actions (splits, bonuses, dividends)."""
        from_d = from_date or (date.today() - timedelta(days=30))
        to_d = to_date or date.today()
        params: Dict[str, str] = {"from": str(from_d), "to": str(to_d)}
        if symbol:
            params["symbol"] = symbol.upper()
        return self._get("/nse/corporate_actions", params, cache_ttl_s=3600)

    def get_bhavcopy(self, trade_date: Optional[date] = None) -> Dict[str, Any]:
        """Get NSE bhavcopy for a date."""
        d = trade_date or date.today()
        return self._get("/nse/bhavcopy", {"date": str(d)}, cache_ttl_s=86400)

    # ── BSE methods ───────────────────────────────────────────────────────────

    def get_bse_quote(self, scripcode: str) -> Dict[str, Any]:
        """Get BSE stock quote by scripcode (e.g. '500325' for RELIANCE)."""
        return self._get("/bse/quote", {"scripcode": scripcode}, cache_ttl_s=60)

    def get_bse_quote_by_symbol(self, nse_symbol: str) -> Dict[str, Any]:
        """Get BSE quote using NSE symbol (auto-maps to scripcode)."""
        scripcode = NSE_TO_BSE_SCRIPCODE.get(nse_symbol.upper())
        if not scripcode:
            return _empty_result(f"No BSE scripcode mapping for NSE symbol {nse_symbol}")
        return self._get("/bse/quote", {"scripcode": scripcode}, cache_ttl_s=60)

    def get_bse_gainers(self) -> Dict[str, Any]:
        """Get BSE top gainers."""
        return self._get("/bse/gainers", cache_ttl_s=120)

    def get_bse_losers(self) -> Dict[str, Any]:
        """Get BSE top losers."""
        return self._get("/bse/losers", cache_ttl_s=120)

    def get_bse_announcements(self, symbol: Optional[str] = None) -> Dict[str, Any]:
        """Get BSE corporate announcements."""
        params = {"symbol": symbol.upper()} if symbol else {}
        return self._get("/bse/announcements", params, cache_ttl_s=300)

    # ── Convenience: normalised quote (tries NSE then BSE) ───────────────────

    def get_best_quote(self, symbol: str) -> Dict[str, Any]:
        """
        Try NSE quote first; fall through to BSE if NSE fails.
        Returns a normalised dict with keys: symbol, last_price, open, high,
        low, close, change_pct, volume, source.
        """
        result = self.get_quote(symbol)
        if result["ok"] and result["data"]:
            raw = result["data"]
            return self._normalise_nse_quote(symbol, raw)

        # BSE fallback
        bse_result = self.get_bse_quote_by_symbol(symbol)
        if bse_result["ok"] and bse_result["data"]:
            return self._normalise_bse_quote(symbol, bse_result["data"])

        return _empty_result(f"Both NSE and BSE quotes failed for {symbol}")

    @staticmethod
    def _normalise_nse_quote(symbol: str, raw: Any) -> Dict[str, Any]:
        """Normalise NSE equityQuote response to a flat dict."""
        try:
            pd_data = raw.get("priceInfo", raw) if isinstance(raw, dict) else {}
            return {
                "ok": True,
                "stale": False,
                "source": "nse_bse_api/nse",
                "error": None,
                "data": {
                    "symbol": symbol,
                    "last_price": pd_data.get("lastPrice") or pd_data.get("close"),
                    "open": pd_data.get("open"),
                    "high": pd_data.get("intraDayHighLow", {}).get("max") or pd_data.get("high"),
                    "low": pd_data.get("intraDayHighLow", {}).get("min") or pd_data.get("low"),
                    "close": pd_data.get("previousClose") or pd_data.get("close"),
                    "change_pct": pd_data.get("pChange") or pd_data.get("change_pct"),
                    "volume": pd_data.get("totalTradedVolume") or pd_data.get("volume"),
                    "raw": raw,
                },
            }
        except Exception as e:
            return _empty_result(f"NSE quote normalise error: {e}")

    @staticmethod
    def _normalise_bse_quote(symbol: str, raw: Any) -> Dict[str, Any]:
        """Normalise BSE quote response to a flat dict."""
        try:
            d = raw if isinstance(raw, dict) else {}
            return {
                "ok": True,
                "stale": False,
                "source": "nse_bse_api/bse",
                "error": None,
                "data": {
                    "symbol": symbol,
                    "last_price": d.get("CurrRate") or d.get("last_price"),
                    "open": d.get("Open"),
                    "high": d.get("High"),
                    "low": d.get("Low"),
                    "close": d.get("PrevClose") or d.get("close"),
                    "change_pct": d.get("PerChange") or d.get("change_pct"),
                    "volume": d.get("TotalTradedQuantity") or d.get("volume"),
                    "raw": raw,
                },
            }
        except Exception as e:
            return _empty_result(f"BSE quote normalise error: {e}")


# ── Module-level singleton ────────────────────────────────────────────────────
_adapter: Optional[NseBseApiAdapter] = None


def get_adapter() -> NseBseApiAdapter:
    """Return the module-level singleton adapter."""
    global _adapter
    if _adapter is None:
        _adapter = NseBseApiAdapter()
    return _adapter

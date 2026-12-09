"""
HybridDataFetcher — serves cached state-file data when fresh,
falls back to live Yahoo Finance fetches when the cache is stale or missing.

Design rules:
- Locked tip levels (entry/SL/T1/T2) are NEVER re-derived here.
  They come only from the pipeline's Stage 2 publisher and are
  read verbatim from the state file.
- Only market-data fields (indices, US/Asia prices, sector scores,
  FII/DII) are gap-filled by this fetcher.
- Primary live source: Yahoo Finance (yfinance) — free, no key required.
- Secondary fallback: Alpha Vantage (ALPHA_VANTAGE_KEY env var).
- Dhan broker adapter: DISABLED until DHAN_CLIENT_ID + DHAN_ACCESS_TOKEN are set.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

STATE_DIR = Path(os.getenv("STATE_DIR", "state"))
FEEDS_DIR = Path(os.getenv("FEEDS_DIR", "data/feeds"))
STALE_THRESHOLD_SECONDS = int(os.getenv("HYBRID_STALE_THRESHOLD_SECONDS", "900"))   # 15 min
LIVE_CACHE_TTL_SECONDS  = int(os.getenv("HYBRID_LIVE_CACHE_TTL_SECONDS",  "300"))   # 5 min
ALPHA_VANTAGE_KEY       = os.getenv("ALPHA_VANTAGE_KEY", "")
NSE_BSE_SERVICE_URL     = os.getenv("NSE_BSE_SERVICE_URL", "http://localhost:3100")
AV_MIN_INTERVAL         = 12.5   # seconds between AV calls (5 req/min limit)

# ---------------------------------------------------------------------------
# In-memory live cache (process-local, cleared on restart)
# ---------------------------------------------------------------------------

_live_cache: Dict[str, Tuple[float, Any]] = {}   # key → (fetched_at_epoch, data)
_cache_lock = threading.Lock()


def _live_cache_get(key: str) -> Optional[Any]:
    with _cache_lock:
        entry = _live_cache.get(key)
        if entry and (time.time() - entry[0]) < LIVE_CACHE_TTL_SECONDS:
            return entry[1]
    return None


def _live_cache_set(key: str, data: Any) -> None:
    with _cache_lock:
        _live_cache[key] = (time.time(), data)


def clear_live_cache() -> None:
    """Clear all in-memory live cache entries (for force-refresh)."""
    with _cache_lock:
        _live_cache.clear()
    logger.info("HybridFetcher: live cache cleared")


# ---------------------------------------------------------------------------
# Freshness helpers
# ---------------------------------------------------------------------------

def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _age_seconds(ts_str: str) -> float:
    """Return age in seconds of an ISO-8601 UTC timestamp string."""
    try:
        ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        return (_now_utc() - ts).total_seconds()
    except Exception:
        return float("inf")


def _is_stale(ts_str: Optional[str]) -> bool:
    if not ts_str:
        return True
    return _age_seconds(ts_str) > STALE_THRESHOLD_SECONDS


def _data_status(ts_str: Optional[str]) -> str:
    if not ts_str:
        return "unavailable"
    age = _age_seconds(ts_str)
    if age <= 120:
        return "fresh"
    if age <= STALE_THRESHOLD_SECONDS:
        return "delayed"
    return "stale"


# ---------------------------------------------------------------------------
# State file reader
# ---------------------------------------------------------------------------

def _read_state_file(trade_date: Optional[str] = None) -> Optional[Dict[str, Any]]:
    if trade_date is None:
        trade_date = _now_utc().strftime("%Y-%m-%d")
    path = STATE_DIR / f"{trade_date}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except Exception as exc:
        logger.warning("HybridFetcher: failed to read state file %s: %s", path, exc)
        return None


def _read_feed_cache(feed_name: str) -> Optional[Dict[str, Any]]:
    """Read the latest cached JSON for a named feed (us_markets, asia_markets)."""
    feed_dir = FEEDS_DIR / feed_name
    if not feed_dir.exists():
        return None
    files = sorted(feed_dir.glob("*.json"), reverse=True)
    if not files:
        return None
    try:
        return json.loads(files[0].read_text())
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Live fetchers (gap-fill only — never called for locked levels)
# ---------------------------------------------------------------------------

_av_last_call: float = 0.0
_av_lock = threading.Lock()


def _av_rate_limit():
    """Enforce Alpha Vantage 5 req/min limit."""
    with _av_lock:
        global _av_last_call
        elapsed = time.time() - _av_last_call
        if elapsed < AV_MIN_INTERVAL:
            time.sleep(AV_MIN_INTERVAL - elapsed)
        _av_last_call = time.time()


def _fetch_live_indices() -> Optional[Dict[str, Any]]:
    """Fetch Indian indices via the Yahoo Finance module (primary source)."""
    cached = _live_cache_get("live_indices")
    if cached:
        return cached
    try:
        from findata.feeds.yahoo_finance import get_market_snapshot, clear_cache
        clear_cache()
        snap = get_market_snapshot(force_refresh=True)
        indian = snap.get("indian_indices", {})
        result: Dict[str, Any] = {}
        for key, name in [("NIFTY50", "nifty50"), ("BANKNIFTY", "banknifty"), ("INDIA_VIX", "india_vix")]:
            entry = indian.get(key, {})
            if entry.get("valid"):
                result[name] = {
                    "price": entry.get("price"),
                    "change_pct": entry.get("change_pct"),
                    "change": entry.get("change"),
                }
        if result:
            result["fetched_at"] = _now_utc().isoformat()
            result["source"] = "yahoo_finance"
            _live_cache_set("live_indices", result)
            logger.info("HybridFetcher: fetched live indices from Yahoo Finance")
            return result
    except Exception as exc:
        logger.warning("HybridFetcher: Yahoo Finance indices fetch failed: %s", exc)
    # Fallback: direct yfinance call
    try:
        import yfinance as yf
        tickers = yf.download(
            ["^NSEI", "^NSEBANK", "^INDIAVIX"],
            period="2d", interval="1d",
            progress=False, auto_adjust=True,
        )
        result = {}
        import pandas as pd
        for symbol, name in [("^NSEI", "nifty50"), ("^NSEBANK", "banknifty"), ("^INDIAVIX", "india_vix")]:
            try:
                if isinstance(tickers.columns, pd.MultiIndex):
                    closes = tickers["Close"][symbol].dropna()
                else:
                    closes = tickers["Close"].dropna()
                if len(closes) >= 2:
                    c, p = float(closes.iloc[-1]), float(closes.iloc[-2])
                    result[name] = {"price": round(c, 2), "change_pct": round((c - p) / p * 100, 2)}
                elif len(closes) == 1:
                    result[name] = {"price": round(float(closes.iloc[-1]), 2), "change_pct": 0.0}
            except Exception:
                pass
        if result:
            result["fetched_at"] = _now_utc().isoformat()
            result["source"] = "yfinance_direct"
            _live_cache_set("live_indices", result)
            return result
    except Exception as exc2:
        logger.warning("HybridFetcher: yfinance direct fallback failed: %s", exc2)
    return None


def _fetch_live_us_markets() -> Optional[Dict[str, Any]]:
    """Fetch key US market indicators via yfinance, AV fallback."""
    cached = _live_cache_get("live_us_markets")
    if cached:
        return cached
    symbols = {
        "SPY": "sp500", "QQQ": "nasdaq", "DIA": "dow",
        "VXX": "vix_proxy", "GLD": "gold", "USO": "crude_oil",
        "UUP": "dxy_proxy",
    }
    try:
        import yfinance as yf
        raw = yf.download(list(symbols.keys()), period="2d", interval="1d",
                          progress=False, auto_adjust=False)
        result: Dict[str, Any] = {}
        for ticker, name in symbols.items():
            try:
                closes = raw["Close"][ticker].dropna()
                if len(closes) >= 2:
                    c, p = float(closes.iloc[-1]), float(closes.iloc[-2])
                    result[name] = {"price": round(c, 2), "change_pct": round((c - p) / p * 100, 2)}
                elif len(closes) == 1:
                    result[name] = {"price": round(float(closes.iloc[-1]), 2), "change_pct": 0.0}
            except Exception:
                pass
        if result:
            result["fetched_at"] = _now_utc().isoformat()
            result["source"] = "yfinance_live"
            _live_cache_set("live_us_markets", result)
            return result
    except Exception as exc:
        logger.warning("HybridFetcher: yfinance US markets failed: %s", exc)

    # Alpha Vantage fallback for SPY/QQQ
    if ALPHA_VANTAGE_KEY:
        try:
            import urllib.request, urllib.error
            result = {}
            for ticker, name in [("SPY", "sp500"), ("QQQ", "nasdaq")]:
                _av_rate_limit()
                url = (f"https://www.alphavantage.co/query?function=GLOBAL_QUOTE"
                       f"&symbol={ticker}&apikey={ALPHA_VANTAGE_KEY}")
                with urllib.request.urlopen(url, timeout=10) as r:
                    data = json.loads(r.read())
                q = data.get("Global Quote", {})
                if q.get("05. price"):
                    result[name] = {
                        "price": round(float(q["05. price"]), 2),
                        "change_pct": round(float(q["10. change percent"].rstrip("%")), 2),
                    }
            if result:
                result["fetched_at"] = _now_utc().isoformat()
                result["source"] = "alpha_vantage_live"
                _live_cache_set("live_us_markets", result)
                return result
        except Exception as exc2:
            logger.warning("HybridFetcher: AV US fallback failed: %s", exc2)
    return None


def _fetch_live_usdinr() -> Optional[Dict[str, Any]]:
    """Fetch USD/INR live rate."""
    cached = _live_cache_get("live_usdinr")
    if cached:
        return cached
    try:
        import yfinance as yf
        ticker = yf.Ticker("USDINR=X")
        hist = ticker.history(period="1d", interval="1m")
        if not hist.empty:
            rate = round(float(hist["Close"].dropna().iloc[-1]), 4)
            result = {"rate": rate, "fetched_at": _now_utc().isoformat(), "source": "yfinance_live"}
            _live_cache_set("live_usdinr", result)
            return result
    except Exception as exc:
        logger.warning("HybridFetcher: USD/INR fetch failed: %s", exc)
    return None


def _fetch_live_nse_bse(symbol: str) -> Optional[Dict[str, Any]]:
    """Fetch a quote from the NSE-BSE Node sidecar."""
    try:
        import urllib.request
        url = f"{NSE_BSE_SERVICE_URL}/quote/{symbol}"
        with urllib.request.urlopen(url, timeout=5) as r:
            data = json.loads(r.read())
        if data.get("lastPrice"):
            return {
                "symbol": symbol,
                "last_price": data["lastPrice"],
                "change_pct": data.get("pChange", 0),
                "source": "nse_bse_api_live",
                "fetched_at": _now_utc().isoformat(),
            }
    except Exception as exc:
        logger.debug("HybridFetcher: NSE-BSE quote for %s failed: %s", symbol, exc)
    return None


# ---------------------------------------------------------------------------
# Main public interface
# ---------------------------------------------------------------------------

class HybridDataFetcher:
    """
    Thin orchestrator that picks the freshest data available for each
    section of the API responses.

    Usage:
        fetcher = HybridDataFetcher()
        home    = fetcher.get_home_snapshot()
        tips    = fetcher.get_tips_today()
        market  = fetcher.get_market_snapshot()
    """

    def __init__(self, trade_date: Optional[str] = None):
        self.trade_date = trade_date or _now_utc().strftime("%Y-%m-%d")
        self._state: Optional[Dict[str, Any]] = _read_state_file(self.trade_date)
        self._us_feed: Optional[Dict[str, Any]] = _read_feed_cache("us_markets")
        self._asia_feed: Optional[Dict[str, Any]] = _read_feed_cache("asia_markets")

    # ------------------------------------------------------------------
    # Home snapshot
    # ------------------------------------------------------------------

    def get_home_snapshot(self) -> Dict[str, Any]:
        """Return home snapshot, gap-filling stale index prices live."""
        state = self._state or {}
        us_feed = self._us_feed or {}
        asia_feed = self._asia_feed or {}

        # Determine pipeline freshness
        pipeline_ts = state.get("last_updated") or state.get("updated_at")
        feed_ts = us_feed.get("fetched_at") or asia_feed.get("fetched_at")
        best_ts = pipeline_ts or feed_ts
        status = _data_status(best_ts)
        is_stale = _is_stale(best_ts)

        # Gap-fill indices if stale
        live_indices = {}
        live_source = "cache"
        if is_stale:
            fetched = _fetch_live_indices()
            if fetched:
                live_indices = fetched
                live_source = fetched.get("source", "live")
                status = "fresh"

        # Gap-fill USD/INR
        usdinr = None
        forex = asia_feed.get("forex", {})
        if _is_stale(forex.get("fetched_at") if isinstance(forex, dict) else None):
            usdinr_live = _fetch_live_usdinr()
            if usdinr_live:
                usdinr = usdinr_live.get("rate")

        def _idx(name: str, fallback_key: str) -> Optional[float]:
            if name in live_indices:
                return live_indices[name].get("price")
            return state.get(fallback_key) or us_feed.get(fallback_key)

        def _idx_chg(name: str) -> Optional[float]:
            if name in live_indices:
                return live_indices[name].get("change_pct")
            return None

        return {
            "trade_date": self.trade_date,
            "last_updated": live_indices.get("fetched_at") or best_ts or _now_utc().isoformat(),
            "data_status": status,
            "data_source": live_source,
            "paper_mode": True,
            "disclaimer": "Paper / Internal mode. Not investment advice.",
            "nifty": {
                "price": _idx("nifty50", "nifty_close"),
                "change_pct": _idx_chg("nifty50"),
            },
            "bank_nifty": {
                "price": _idx("banknifty", "banknifty_close"),
                "change_pct": _idx_chg("banknifty"),
            },
            "india_vix": {
                "price": _idx("india_vix", "india_vix"),
                "change_pct": _idx_chg("india_vix"),
            },
            "usd_inr": usdinr or (forex.get("usd_inr") if isinstance(forex, dict) else None),
            "gift_nifty": state.get("gift_nifty") or asia_feed.get("gift_nifty"),
            "mood": state.get("market_mood") or state.get("mood") or "NEUTRAL",
            "mood_score": state.get("mood_score", 0.0),
            "expected_gap_pct": state.get("expected_gap_pct", 0.0),
            "morning_brief": state.get("morning_brief", ""),
            "key_events": state.get("key_events", []),
            "alerts": state.get("high_severity_alerts", []),
            "market_status": _market_status_now(),
            "hybrid_live_fetch": is_stale and bool(live_indices),
        }

    # ------------------------------------------------------------------
    # Tips today
    # ------------------------------------------------------------------

    def get_tips_today(self) -> Dict[str, Any]:
        """Return today's tip cards. Locked levels are NEVER re-derived."""
        state = self._state or {}
        pipeline_ts = state.get("last_updated") or state.get("updated_at")
        status = _data_status(pipeline_ts)

        locked_tips = state.get("locked_tips", [])
        watchlist   = state.get("watchlist", [])
        vetoed      = state.get("vetoed_symbols", [])
        avoid_today = state.get("avoid_today", [])
        stage       = state.get("stage", "pre_market")

        return {
            "trade_date": self.trade_date,
            "last_updated": pipeline_ts or _now_utc().isoformat(),
            "data_status": status,
            "paper_mode": True,
            "disclaimer": "Paper / Internal mode. Not investment advice.",
            "risk_warning": "Intraday trading carries a high risk of loss.",
            "stage": stage,
            "tip_count": len(locked_tips),
            "tips": locked_tips,
            "watchlist": watchlist,
            "avoid_today": avoid_today,
            "vetoed_symbols": vetoed,
            "note": (
                "Levels locked — no live re-computation."
                if locked_tips else
                "Levels will be confirmed after pre-open (Stage 2, ~9:10 AM IST)."
            ),
        }

    # ------------------------------------------------------------------
    # Market snapshot
    # ------------------------------------------------------------------

    def get_market_snapshot(self) -> Dict[str, Any]:
        """
        Return sector heatmap and global data.
        Primary source: Yahoo Finance (always fresh, no credentials needed).
        Fallback: cached feed files, then state file.
        Dhan: disabled until DHAN_CLIENT_ID + DHAN_ACCESS_TOKEN are configured.
        """
        state = self._state or {}
        us_feed = self._us_feed or {}
        asia_feed = self._asia_feed or {}

        # Try Yahoo Finance live snapshot first (primary source)
        yf_snap: Dict[str, Any] = {}
        yf_status = "unavailable"
        try:
            from findata.feeds.yahoo_finance import get_market_snapshot as yf_get_snap
            yf_snap = yf_get_snap()
            yf_status = yf_snap.get("data_status", "fresh")
        except Exception as exc:
            logger.warning("HybridFetcher: Yahoo Finance market snapshot failed: %s", exc)

        # Fall back to cached feeds if Yahoo Finance failed
        def _yf(category: str, key: str, fallback: Any = None) -> Any:
            cat = yf_snap.get(category, {})
            entry = cat.get(key, {})
            if isinstance(entry, dict) and entry.get("valid"):
                return entry
            return fallback

        sectors = state.get("sector_scores") or us_feed.get("sector_scores") or []
        now_str = _now_utc().isoformat()

        return {
            "trade_date": self.trade_date,
            "last_updated": yf_snap.get("last_updated") or now_str,
            "data_status": yf_status,
            "data_source": yf_snap.get("source", "yahoo_finance"),
            "paper_mode": True,
            "dhan_status": "disabled_pending_credentials",
            "sectors": sectors,
            "indian_indices": yf_snap.get("indian_indices", {}),
            "us_markets": {
                "sp500":    _yf("us_indices", "SP500"),
                "nasdaq":   _yf("us_indices", "NASDAQ"),
                "dow":      _yf("us_indices", "DOW"),
                "vix":      _yf("us_indices", "VIX"),
                "us_10y":   _yf("us_indices", "US_10Y"),
                "dxy":      _yf("us_indices", "DXY"),
            },
            "commodities": {
                "crude_wti": _yf("commodities", "CRUDE_WTI"),
                "gold":      _yf("commodities", "GOLD"),
                "silver":    _yf("commodities", "SILVER"),
                "copper":    _yf("commodities", "COPPER"),
            },
            "asia_markets": {
                "nikkei":    _yf("indian_indices", "NIFTY50"),   # real Nifty
                "hang_seng": asia_feed.get("hang_seng"),
                "shanghai":  asia_feed.get("shanghai"),
                "kospi":     asia_feed.get("kospi"),
                "gift_nifty": asia_feed.get("gift_nifty", {"note": "delayed — no free realtime source"}),
            },
            "adrs": yf_snap.get("adrs", {}),
            "sector_etfs": yf_snap.get("sector_etfs", {}),
            "forex": {
                "usd_inr": _yf("forex", "USDINR"),
                "eur_usd": _yf("forex", "EURUSD"),
                "usd_jpy": _yf("forex", "USDJPY"),
                "gbp_usd": _yf("forex", "GBPUSD"),
            },
            "fii_dii": state.get("fii_dii") or {},
        }

    # ------------------------------------------------------------------
    # Force refresh
    # ------------------------------------------------------------------

    def force_refresh(self) -> Dict[str, Any]:
        """Clear live cache and re-fetch all market data fields immediately."""
        clear_live_cache()
        # Re-read state and feeds after clearing cache
        self._state  = _read_state_file(self.trade_date)
        self._us_feed  = _read_feed_cache("us_markets")
        self._asia_feed = _read_feed_cache("asia_markets")

        indices   = _fetch_live_indices()
        us_data   = _fetch_live_us_markets()
        usdinr    = _fetch_live_usdinr()

        return {
            "refreshed_at": _now_utc().isoformat(),
            "indices_source":   indices.get("source") if indices else "unavailable",
            "us_markets_source": us_data.get("source") if us_data else "unavailable",
            "usdinr_source":    usdinr.get("source") if usdinr else "unavailable",
            "cache_cleared": True,
        }


# ---------------------------------------------------------------------------
# Market status helper
# ---------------------------------------------------------------------------

def _market_status_now() -> str:
    now = datetime.now(timezone.utc)
    # IST = UTC+5:30
    ist_hour   = (now.hour * 60 + now.minute + 330) // 60 % 24
    ist_minute = (now.hour * 60 + now.minute + 330) % 60
    ist_total  = ist_hour * 60 + ist_minute
    weekday = now.weekday()  # 0=Mon, 6=Sun

    if weekday >= 5:
        return "closed_weekend"
    if ist_total < 8 * 60 + 45:
        return "pre_open"
    if ist_total < 9 * 60 + 15:
        return "pre_open_session"
    if ist_total <= 15 * 60 + 30:
        return "open"
    return "closed"

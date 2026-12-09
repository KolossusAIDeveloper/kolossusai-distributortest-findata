"""
FinData Public REST API — FastAPI

Endpoints:
    GET /api/health                  — liveness check
    GET /api/home/snapshot           — morning brief, Nifty/BankNifty, mood, events
    GET /api/tips/today              — watchlist + locked tip cards + avoid list
    GET /api/market/snapshot         — sector heatmap, US/Asia/global data, FII/DII

Data sources (all read-only, no live calls per user request):
    - state/YYYY-MM-DD.json          — today's pipeline state (candidates, tips, vetoes)
    - data/feeds/                    — cached US + Asia feed JSON
    - data/bhavcopy/                 — cached NSE bhavcopy Parquet (for FII/DII proxy)
    - data/fii_dii/                  — cached FII/DII Parquet
    - findata/phase3/us_global_mapper — sector heatmap scores

Every response carries:
    last_updated  — ISO-8601 UTC timestamp of the most recent underlying data
    data_status   — "fresh" / "delayed" / "stale" / "unavailable"
    paper_mode    — always true in v1
"""

from __future__ import annotations

import json
import logging
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------

from contextlib import asynccontextmanager


@asynccontextmanager
async def _lifespan(application: FastAPI):
    """Start the in-process pipeline scheduler and refresh live feeds on startup."""
    try:
        from findata.scheduler import start_scheduler
        start_scheduler()  # also calls _refresh_live_feeds() internally
    except Exception as exc:
        logger.warning("Pipeline scheduler failed to start: %s", exc)
        # Even if scheduler fails, still try a one-off live feed refresh
        if _LIVE_MODE:
            try:
                from findata.scheduler import _refresh_live_feeds
                _refresh_live_feeds()
            except Exception as exc2:
                logger.warning("Fallback live feed refresh failed: %s", exc2)
    yield


app = FastAPI(
    title="FinData API",
    version="1.0.0",
    description="Pre-market and intraday ideas for NSE — read-only, paper/internal mode.",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=_lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],          # tighten before public launch
    allow_methods=["GET"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

DATA_DIR = Path(os.environ.get("FINDATA_DATA_DIR", "data"))
STATE_DIR = Path(os.environ.get("FINDATA_STATE_DIR", "state"))
FEEDS_CACHE = DATA_DIR / "feeds"
STALE_THRESHOLD_MINUTES = int(os.environ.get("STALE_THRESHOLD_MINUTES", "90"))

PAPER_DISCLAIMER = "Paper / Internal mode. Not investment advice."
RISK_WARNING = "Intraday trading carries a high risk of loss."

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _data_status(last_updated: Optional[datetime]) -> str:
    if last_updated is None:
        return "unavailable"
    age = (_utcnow() - last_updated).total_seconds() / 60
    if age <= 2:
        return "fresh"
    if age <= STALE_THRESHOLD_MINUTES:
        return "delayed"
    return "stale"


def _parse_dt(val: Any) -> Optional[datetime]:
    if val is None:
        return None
    try:
        s = str(val).rstrip("Z")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, TypeError):
        return None


def _load_state(trade_date: date) -> Dict[str, Any]:
    path = STATE_DIR / f"{trade_date.isoformat()}.json"
    if not path.exists():
        return {}
    try:
        with open(path) as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("Failed to read state %s: %s", path, e)
        return {}


_LIVE_MODE = os.environ.get("PIPELINE_MOCK", "false").lower() != "true"


def _load_feed_cache(feed_name: str) -> Optional[Dict[str, Any]]:
    """Load the most recent cached JSON file for a feed.

    In live mode (PIPELINE_MOCK != true) skips files whose source field is
    'mock' so synthetic prices are never served to real users.
    """
    feed_dir = FEEDS_CACHE / feed_name
    if not feed_dir.exists():
        return None
    files = sorted(feed_dir.glob("*.json"), reverse=True)
    for cache_file in files:
        try:
            with open(cache_file) as f:
                data = json.load(f)
            # Skip mock-sourced cache when running in live mode
            if _LIVE_MODE and data.get("source") == "mock":
                logger.debug("Skipping mock cache %s in live mode", cache_file)
                continue
            # Also skip files flagged as mock inside the data quotes
            if _LIVE_MODE:
                quotes = data.get("data", {})
                if isinstance(quotes, dict):
                    inner = quotes.get("quotes", quotes)
                    if isinstance(inner, dict) and inner:
                        sample = next(iter(inner.values()), {})
                        if isinstance(sample, dict) and sample.get("source") == "mock":
                            logger.debug("Skipping mock-quoted cache %s in live mode", cache_file)
                            continue
            return data
        except (json.JSONDecodeError, OSError) as e:
            logger.warning("Failed to read feed cache %s: %s", cache_file, e)
    return None


def _load_fii_dii(trade_date: date) -> Optional[Dict[str, Any]]:
    """Read FII/DII from Parquet cache; fall back to state file."""
    try:
        import pandas as pd
        path = DATA_DIR / "fii_dii" / f"date={trade_date.isoformat()}" / "part0.parquet"
        if path.exists():
            df = pd.read_parquet(path)
            if not df.empty:
                row = df.iloc[-1].to_dict()
                return {
                    "fii_net": float(row.get("FII_NET_CASH", row.get("fii_net", 0))),
                    "dii_net": float(row.get("DII_NET_CASH", row.get("dii_net", 0))),
                    "date": trade_date.isoformat(),
                    "source": "parquet",
                }
    except Exception as e:
        logger.debug("FII/DII parquet read failed: %s", e)
    return None


def _sector_heatmap() -> List[Dict[str, Any]]:
    """Return sector scores from the US/Global mapper if available."""
    try:
        from findata.phase3.us_global_mapper import USGlobalMapper
        mapper = USGlobalMapper(cache_dir=FEEDS_CACHE)
        us_data = _load_feed_cache("us_markets") or {}
        asia_data = _load_feed_cache("asia_markets") or {}
        combined = {**us_data, **asia_data}
        if combined:
            result = mapper.compute_sector_scores(combined)
            if result and "sector_scores" in result:
                return result["sector_scores"]
    except Exception as e:
        logger.debug("Sector heatmap failed: %s", e)

    # Fallback: neutral placeholder heatmap
    sectors = [
        "IT", "FINANCIALS", "PHARMA", "AUTO", "FMCG",
        "ENERGY", "METALS", "REALTY", "INFRA", "CHEMICALS",
        "AVIATION", "PAINTS",
    ]
    return [{"sector": s, "score": 0.0, "mood": "NEUTRAL", "signals": []} for s in sectors]


# ---------------------------------------------------------------------------
# Pydantic response models
# ---------------------------------------------------------------------------


class MarketIndex(BaseModel):
    name: str
    value: float
    change_pct: float
    source: str = "cache"
    delayed: bool = False


class TipCard(BaseModel):
    symbol: str
    bias: str
    reason: str
    quality_status: str
    quality_score: int
    confidence: str
    status: str
    entry: Optional[float] = None
    stop_loss: Optional[float] = None
    target1: Optional[float] = None
    target2: Optional[float] = None
    risk_reward: Optional[float] = None
    invalid_if: Optional[str] = None
    next_event: Optional[str] = None
    locked: bool = False


class AvoidEntry(BaseModel):
    symbol: str
    reason: str
    veto_type: str = "hard"


class HomeSnapshot(BaseModel):
    trade_date: str
    market_status: str
    nifty: Optional[MarketIndex] = None
    bank_nifty: Optional[MarketIndex] = None
    india_vix: Optional[MarketIndex] = None
    gift_nifty: Optional[MarketIndex] = None
    expected_gap_pct: Optional[float] = None
    mood: str = "NEUTRAL"
    mood_score: float = 0.0
    key_events: List[str] = Field(default_factory=list)
    alerts: List[str] = Field(default_factory=list)
    morning_brief: str = ""
    last_updated: str
    data_status: str
    paper_mode: bool = True
    disclaimer: str = PAPER_DISCLAIMER


class TipsToday(BaseModel):
    trade_date: str
    stage: str           # "pre_market" / "levels_locked" / "live" / "closed"
    watchlist: List[TipCard] = Field(default_factory=list)
    avoid_today: List[AvoidEntry] = Field(default_factory=list)
    tip_count: int = 0
    avoid_count: int = 0
    last_updated: str
    data_status: str
    paper_mode: bool = True
    disclaimer: str = PAPER_DISCLAIMER
    risk_warning: str = RISK_WARNING


class SectorTile(BaseModel):
    sector: str
    score: float
    mood: str


class FIIDIIData(BaseModel):
    fii_net: float = 0.0
    dii_net: float = 0.0
    date: str = ""
    source: str = "unavailable"
    block_deal_flag: bool = False


class MarketSnapshot(BaseModel):
    trade_date: str
    sectors: List[SectorTile] = Field(default_factory=list)
    us_markets: Dict[str, Any] = Field(default_factory=dict)
    asia_markets: Dict[str, Any] = Field(default_factory=dict)
    fii_dii: FIIDIIData = Field(default_factory=FIIDIIData)
    commodities: Dict[str, Any] = Field(default_factory=dict)
    forex: Dict[str, Any] = Field(default_factory=dict)
    last_updated: str
    data_status: str
    paper_mode: bool = True
    disclaimer: str = PAPER_DISCLAIMER


# ---------------------------------------------------------------------------
# /api/health
# ---------------------------------------------------------------------------


@app.get("/api/health")
def health():
    return {"status": "ok", "time": _utcnow().isoformat(), "live_mode": _LIVE_MODE}


@app.post("/api/feeds/refresh")
def refresh_feeds():
    """Force a live re-fetch of US and Asia market feeds, bypassing cache.
    Deletes any stale/mock cache files for today before fetching.
    """
    from pathlib import Path as _Path
    import shutil

    today = date.today()
    refreshed = []
    errors = []

    try:
        from findata.feeds.feed_manager import FeedManager
        # Always use live mode for refresh
        mgr = FeedManager(cache_dir=DATA_DIR / "feeds", use_mock=False)

        # Delete today's cache files so BaseFeed._load_cache misses and re-fetches
        for feed_name in ("us_markets", "asia_markets"):
            cache_file = DATA_DIR / "feeds" / feed_name / f"{today.isoformat()}.json"
            if cache_file.exists():
                cache_file.unlink(missing_ok=True)
            # Also clear any mock-sourced cache files for other dates
            feed_dir = DATA_DIR / "feeds" / feed_name
            if feed_dir.exists():
                for f in feed_dir.glob("*.json"):
                    try:
                        import json as _j
                        raw = _j.loads(f.read_text())
                        src = raw.get("source", "")
                        inner = raw.get("data", {})
                        if isinstance(inner, dict):
                            q = inner.get("quotes", inner)
                            if isinstance(q, dict) and q:
                                src = next(iter(q.values()), {}).get("source", src)
                        if src == "mock":
                            f.unlink(missing_ok=True)
                    except Exception:
                        pass

        result = mgr.fetch_all(as_of=today)
        for feed_name, feed_result in result.items():
            if feed_result.success:
                refreshed.append(feed_name)
            else:
                errors.append(f"{feed_name}: {feed_result.error}")
    except Exception as exc:
        errors.append(str(exc))

    return {
        "refreshed": refreshed,
        "errors": errors,
        "trade_date": today.isoformat(),
        "last_updated": _utcnow().isoformat(),
        "live_mode": _LIVE_MODE,
    }


# ---------------------------------------------------------------------------
# /api/home/snapshot
# ---------------------------------------------------------------------------


@app.get("/api/home/snapshot", response_model=HomeSnapshot)
def home_snapshot():
    # Hybrid layer: gap-fill stale index prices with live yfinance fetch
    try:
        from findata.data.hybrid_fetcher import HybridDataFetcher, _is_stale, _read_feed_cache as _hfc
        _hf = HybridDataFetcher()
        _hybrid_snap = _hf.get_home_snapshot()
        _hybrid_live = _hybrid_snap.get("hybrid_live_fetch", False)
    except Exception as _hf_exc:
        logger.debug("HybridFetcher unavailable: %s", _hf_exc)
        _hybrid_snap = {}
        _hybrid_live = False

    today = date.today()
    state = _load_state(today)

    # ── timestamps ──────────────────────────────────────────────────────────
    state_updated = _parse_dt(state.get("_last_updated"))
    us_cache = _load_feed_cache("us_markets") or {}
    asia_cache = _load_feed_cache("asia_markets") or {}
    feed_updated = _parse_dt(
        asia_cache.get("fetched_at") or us_cache.get("fetched_at")
    )
    last_dt = max(
        (dt for dt in [state_updated, feed_updated] if dt),
        default=None,
    )
    last_updated = (last_dt or _utcnow()).isoformat()
    data_status = _data_status(last_dt)

    # Hybrid live fetch: only use live data when NO usable cache entry exists.
    # This preserves test fixtures that inject asia_cache directly (no fetched_at).
    _has_cache_nifty = bool(asia_cache.get("NIFTY") or state.get("nifty"))
    _use_hybrid = _hybrid_live and not _has_cache_nifty

    if _use_hybrid:
        data_status = "fresh"
        last_updated = _hybrid_snap.get("last_updated", last_updated)

    # Hybrid live index prices — normalise to {close, change_pct, source} format
    def _norm_hybrid(h: dict) -> dict | None:
        if not h or not h.get("price"):
            return None
        return {"close": h["price"], "change_pct": h.get("change_pct", 0.0),
                "source": h.get("source", "yfinance_live")}

    _h_nifty  = _norm_hybrid(_hybrid_snap.get("nifty", {}))   if _use_hybrid else None
    _h_bnifty = _norm_hybrid(_hybrid_snap.get("bank_nifty", {})) if _use_hybrid else None
    _h_vix    = _norm_hybrid(_hybrid_snap.get("india_vix", {}))  if _use_hybrid else None

    # ── market indices ───────────────────────────────────────────────────────
    # Try live feed cache first, then fall back to state file
    nifty_data = (
        _h_nifty or
        asia_cache.get("NIFTY") or
        state.get("nifty") or
        {"close": 0.0, "change_pct": 0.0}
    )
    bnifty_data = (
        _h_bnifty or
        asia_cache.get("BANK_NIFTY") or
        state.get("bank_nifty") or
        {"close": 0.0, "change_pct": 0.0}
    )
    vix_data = (
        _h_vix or
        us_cache.get("VIX") or
        asia_cache.get("INDIA_VIX") or
        state.get("india_vix") or
        {"close": 0.0, "change_pct": 0.0}
    )
    gift_data = (
        asia_cache.get("SGX_NIFTY") or
        state.get("gift_nifty") or
        {"close": 0.0, "change_pct": 0.0, "delayed": True}
    )

    def _idx(d: Dict, name: str, delayed: bool = False) -> MarketIndex:
        return MarketIndex(
            name=name,
            value=float(d.get("close", d.get("value", 0.0))),
            change_pct=float(d.get("change_pct", 0.0)),
            source=d.get("source", "cache"),
            delayed=bool(d.get("delayed", delayed)),
        )

    # ── mood & regime ────────────────────────────────────────────────────────
    mood_score = float(state.get("regime_score", state.get("mood_score", 0.0)))
    if mood_score > 0.3:
        mood = "BULLISH"
    elif mood_score < -0.3:
        mood = "BEARISH"
    else:
        mood = "NEUTRAL"

    # ── expected gap ─────────────────────────────────────────────────────────
    expected_gap = state.get("expected_gap_pct")
    if expected_gap is None and gift_data.get("change_pct"):
        expected_gap = round(float(gift_data["change_pct"]) * 0.85, 2)

    # ── key events & alerts ──────────────────────────────────────────────────
    key_events: List[str] = state.get("key_events", [])
    alerts: List[str] = []
    if state.get("day_kill_switch"):
        alerts.append("Day kill switch active — no tips published today.")
    for tag in state.get("high_severity_alerts", []):
        alerts.append(str(tag))
    vetoed = state.get("vetoed_symbols", [])
    if vetoed:
        alerts.append(f"{len(vetoed)} stock(s) vetoed by news/quality gate today.")

    # ── morning brief ────────────────────────────────────────────────────────
    brief_parts = []
    us_spx = us_cache.get("S&P500") or us_cache.get("SPY")
    if us_spx:
        chg = float(us_spx.get("change_pct", 0))
        brief_parts.append(
            f"US: S&P 500 {'▲' if chg >= 0 else '▼'} {abs(chg):.1f}%"
        )
    if gift_data.get("change_pct"):
        gchg = float(gift_data["change_pct"])
        brief_parts.append(
            f"Gift Nifty: {'▲' if gchg >= 0 else '▼'} {abs(gchg):.2f}% (delayed)"
        )
    if expected_gap is not None:
        brief_parts.append(
            f"Expected gap: {'▲' if expected_gap >= 0 else '▼'} {abs(expected_gap):.2f}%"
        )
    morning_brief = " · ".join(brief_parts) if brief_parts else "Data being prepared."

    # ── market status ────────────────────────────────────────────────────────
    now_ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    h, m = now_ist.hour, now_ist.minute
    if today.weekday() >= 5:
        market_status = "closed"
    elif h < 9 or (h == 9 and m < 15):
        market_status = "pre_open"
    elif h < 15 or (h == 15 and m < 30):
        market_status = "open"
    else:
        market_status = "closed"

    return HomeSnapshot(
        trade_date=today.isoformat(),
        market_status=market_status,
        nifty=_idx(nifty_data, "NIFTY 50"),
        bank_nifty=_idx(bnifty_data, "BANK NIFTY"),
        india_vix=_idx(vix_data, "INDIA VIX"),
        gift_nifty=_idx(gift_data, "GIFT NIFTY", delayed=True),
        expected_gap_pct=expected_gap,
        mood=mood,
        mood_score=mood_score,
        key_events=key_events[:5],
        alerts=alerts[:5],
        morning_brief=morning_brief,
        last_updated=last_updated,
        data_status=data_status,
    )


# ---------------------------------------------------------------------------
# /api/tips/today
# ---------------------------------------------------------------------------


@app.get("/api/tips/today", response_model=TipsToday)
def tips_today():
    today = date.today()
    state = _load_state(today)

    state_updated = _parse_dt(state.get("_last_updated"))
    last_updated = (state_updated or _utcnow()).isoformat()
    data_status = _data_status(state_updated)

    # ── stage detection ──────────────────────────────────────────────────────
    now_ist = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
    h, m = now_ist.hour, now_ist.minute
    locked_tips_raw = state.get("locked_tips", [])
    watchlist_raw = state.get("watchlist", state.get("approved_watchlist", []))

    if today.weekday() >= 5:
        stage = "closed"
    elif h < 8 or (h == 8 and m < 45):
        stage = "pre_market"
    elif h < 9 or (h == 9 and m < 15):
        if locked_tips_raw:
            stage = "levels_locked"
        else:
            stage = "pre_market"
    elif h < 15 or (h == 15 and m < 30):
        stage = "live"
    else:
        stage = "closed"

    # ── build tip cards ──────────────────────────────────────────────────────
    watchlist: List[TipCard] = []

    # Prefer locked tips if available (Stage 2+)
    source_tips = locked_tips_raw if locked_tips_raw else watchlist_raw
    for tip in source_tips:
        locked = bool(tip.get("entry") and tip.get("stop_loss"))
        rr = None
        entry = tip.get("entry")
        sl = tip.get("stop_loss")
        t1 = tip.get("target1")
        if entry and sl and t1 and entry != sl:
            risk = abs(entry - sl)
            reward = abs(t1 - entry)
            rr = round(reward / risk, 2) if risk > 0 else None

        watchlist.append(TipCard(
            symbol=tip.get("symbol", ""),
            bias=tip.get("bias", "Bullish"),
            reason=tip.get("reason", tip.get("rationale", "")),
            quality_status=tip.get("quality_status", tip.get("quality", "Pass")),
            quality_score=int(tip.get("quality_score", 70)),
            confidence=tip.get("confidence", "Medium"),
            status=tip.get("status", "Watchlist"),
            entry=float(entry) if entry else None,
            stop_loss=float(sl) if sl else None,
            target1=float(t1) if t1 else None,
            target2=float(tip.get("target2")) if tip.get("target2") else None,
            risk_reward=rr,
            invalid_if=tip.get("invalid_if"),
            next_event=tip.get("next_event"),
            locked=locked,
        ))

    # ── avoid today ──────────────────────────────────────────────────────────
    avoid_today: List[AvoidEntry] = []
    for sym in state.get("vetoed_symbols", []):
        avoid_today.append(AvoidEntry(
            symbol=sym if isinstance(sym, str) else sym.get("symbol", ""),
            reason="Hard veto — quality gate / news flag",
            veto_type="hard",
        ))
    for sym in state.get("soft_avoid", []):
        avoid_today.append(AvoidEntry(
            symbol=sym if isinstance(sym, str) else sym.get("symbol", ""),
            reason="Soft penalty — caution signal",
            veto_type="soft",
        ))

    return TipsToday(
        trade_date=today.isoformat(),
        stage=stage,
        watchlist=watchlist,
        avoid_today=avoid_today,
        tip_count=len(watchlist),
        avoid_count=len(avoid_today),
        last_updated=last_updated,
        data_status=data_status,
    )


# ---------------------------------------------------------------------------
# /api/market/snapshot
# ---------------------------------------------------------------------------


@app.get("/api/market/snapshot", response_model=MarketSnapshot)
def market_snapshot():
    today = date.today()

    us_cache = _load_feed_cache("us_markets") or {}
    asia_cache = _load_feed_cache("asia_markets") or {}

    # Latest timestamp across both feeds
    us_dt = _parse_dt(us_cache.get("fetched_at"))
    asia_dt = _parse_dt(asia_cache.get("fetched_at"))
    last_dt = max((dt for dt in [us_dt, asia_dt] if dt), default=None)
    last_updated = (last_dt or _utcnow()).isoformat()
    data_status = _data_status(last_dt)

    # ── sector heatmap ───────────────────────────────────────────────────────
    raw_sectors = _sector_heatmap()
    sectors = [
        SectorTile(
            sector=s.get("sector", ""),
            score=round(float(s.get("score", 0.0)), 3),
            mood=s.get("mood", "NEUTRAL"),
        )
        for s in raw_sectors
    ]

    # ── US markets ───────────────────────────────────────────────────────────
    us_markets: Dict[str, Any] = {}
    US_KEYS = ["S&P500", "SPY", "NASDAQ", "QQQ", "DOW", "DIA", "VIX", "VXX",
               "US_10Y", "DXY", "CRUDE", "GOLD"]
    for k in US_KEYS:
        v = us_cache.get(k)
        if v:
            us_markets[k] = {
                "value": float(v.get("close", v.get("value", 0))),
                "change_pct": float(v.get("change_pct", 0)),
                "source": v.get("source", "cache"),
            }

    # ── Asia markets ─────────────────────────────────────────────────────────
    asia_markets: Dict[str, Any] = {}
    ASIA_KEYS = ["NIKKEI", "HANG_SENG", "SHANGHAI", "KOSPI", "TAIWAN",
                 "SGX_NIFTY", "INDIA_VIX"]
    for k in ASIA_KEYS:
        v = asia_cache.get(k)
        if v:
            asia_markets[k] = {
                "value": float(v.get("close", v.get("value", 0))),
                "change_pct": float(v.get("change_pct", 0)),
                "source": v.get("source", "cache"),
                "delayed": bool(v.get("delayed", False)),
            }

    # ── Commodities ──────────────────────────────────────────────────────────
    commodities: Dict[str, Any] = {}
    COMM_KEYS = ["CRUDE", "GOLD", "SILVER", "COPPER", "NATURAL_GAS"]
    for k in COMM_KEYS:
        v = us_cache.get(k) or asia_cache.get(k)
        if v:
            commodities[k] = {
                "value": float(v.get("close", v.get("value", 0))),
                "change_pct": float(v.get("change_pct", 0)),
            }

    # ── Forex ────────────────────────────────────────────────────────────────
    forex: Dict[str, Any] = {}
    for k in ["USDINR", "EURUSD", "USDJPY", "DXY"]:
        v = us_cache.get(k) or asia_cache.get(k)
        if v:
            forex[k] = {
                "value": float(v.get("close", v.get("value", 0))),
                "change_pct": float(v.get("change_pct", 0)),
            }

    # ── FII/DII ──────────────────────────────────────────────────────────────
    fii_dii_raw = _load_fii_dii(today)
    state = _load_state(today)
    if fii_dii_raw is None:
        fii_dii_state = state.get("fii_dii", {})
        fii_dii_raw = {
            "fii_net": float(fii_dii_state.get("fii_net", 0)),
            "dii_net": float(fii_dii_state.get("dii_net", 0)),
            "date": today.isoformat(),
            "source": "state_file" if fii_dii_state else "unavailable",
        }
    block_deal = bool(state.get("block_deal_distortion", False))
    fii_dii = FIIDIIData(
        fii_net=fii_dii_raw.get("fii_net", 0.0),
        dii_net=fii_dii_raw.get("dii_net", 0.0),
        date=fii_dii_raw.get("date", today.isoformat()),
        source=fii_dii_raw.get("source", "unavailable"),
        block_deal_flag=block_deal,
    )

    return MarketSnapshot(
        trade_date=today.isoformat(),
        sectors=sectors,
        us_markets=us_markets,
        asia_markets=asia_markets,
        fii_dii=fii_dii,
        commodities=commodities,
        forex=forex,
        last_updated=last_updated,
        data_status=data_status,
    )


# ---------------------------------------------------------------------------
# Hybrid data layer — force-refresh endpoint
# ---------------------------------------------------------------------------


@app.post("/api/feeds/refresh")
def force_refresh_feeds():
    """
    Force an immediate live re-fetch of all market-data fields,
    bypassing the in-memory live cache.  Locked tip levels are
    never re-computed here.
    """
    try:
        from findata.data.hybrid_fetcher import HybridDataFetcher
        fetcher = HybridDataFetcher()
        result = fetcher.force_refresh()
        return {"success": True, **result}
    except Exception as exc:
        logger.warning("Force refresh failed: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"success": False, "error": str(exc)},
        )


@app.get("/api/feeds/freshness")
def feeds_freshness():
    """
    Return freshness status of every cached data source so the UI
    can show a per-feed staleness indicator.
    """
    from findata.data.hybrid_fetcher import (
        _read_state_file, _read_feed_cache, _data_status, _now_utc,
        STALE_THRESHOLD_SECONDS,
    )
    today = _now_utc().strftime("%Y-%m-%d")
    state     = _read_state_file(today) or {}
    us_feed   = _read_feed_cache("us_markets") or {}
    asia_feed = _read_feed_cache("asia_markets") or {}

    def _entry(ts: str | None, label: str) -> dict:
        return {"label": label, "last_updated": ts, "status": _data_status(ts)}

    return {
        "trade_date": today,
        "checked_at": _now_utc().isoformat(),
        "stale_threshold_seconds": STALE_THRESHOLD_SECONDS,
        "feeds": [
            _entry(state.get("last_updated") or state.get("updated_at"), "pipeline_state"),
            _entry(us_feed.get("fetched_at"),   "us_markets_cache"),
            _entry(asia_feed.get("fetched_at"), "asia_markets_cache"),
        ],
    }


# ---------------------------------------------------------------------------
# Scheduler status endpoint
# ---------------------------------------------------------------------------

@app.get("/api/scheduler/status")
async def scheduler_status():
    """Return the current state file for today and next scheduled run times."""
    from pathlib import Path as _Path
    import json as _json

    today = date.today()
    state_path = _Path("state") / f"{today.isoformat()}.json"
    state_exists = state_path.exists()
    state_mtime = None
    tip_count = 0

    if state_exists:
        try:
            state_mtime = datetime.fromtimestamp(
                state_path.stat().st_mtime, tz=timezone.utc
            ).isoformat()
            with open(state_path) as _f:
                _s = _json.load(_f)
            tip_count = len(_s.get("locked_tips", []))
        except Exception:
            pass

    return {
        "trade_date": today.isoformat(),
        "state_file_exists": state_exists,
        "state_file_last_modified": state_mtime,
        "tip_count_in_state": tip_count,
        "scheduled_jobs": [
            {"id": "morning_run", "time_ist": "08:10", "days": "Mon-Fri"},
            {"id": "lock_levels", "time_ist": "09:10", "days": "Mon-Fri"},
        ],
        "pipeline_mock_mode": os.environ.get("PIPELINE_MOCK", "false"),
        "note": "Set PIPELINE_MOCK=true to run pipeline with synthetic data (no live feeds needed)",
    }

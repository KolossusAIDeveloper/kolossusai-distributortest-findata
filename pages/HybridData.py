"""
Hybrid Data Layer — Phase 8 add-on
Serves cached data when fresh; gap-fills stale fields with live yfinance /
Alpha Vantage / NSE-BSE API fetches. Shows a per-feed freshness indicator
and a Force Live Refresh button.
"""

from __future__ import annotations

import sys, os
_app_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _app_root not in sys.path:
    sys.path.insert(0, _app_root)


import json
import time
from datetime import datetime, timezone
from pathlib import Path

import streamlit as st

st.set_page_config(
    page_title="FinData — Hybrid Data",
    page_icon="🔄",
    layout="wide",
)

# ── Paper/Internal banner ────────────────────────────────────────────────────
st.warning(
    "⚠️ **Paper / Internal mode. Not investment advice.**  "
    "Intraday trading carries a high risk of loss.",
    icon="🛡️",
)

st.title("🔄 Hybrid Data Layer")
st.caption(
    "Serves cached pipeline data when fresh (< 15 min). "
    "Auto gap-fills stale market fields with live yfinance / Alpha Vantage fetches. "
    "Locked tip levels (entry/SL/T1/T2) are **never** re-derived here."
)

# ── Import HybridDataFetcher ─────────────────────────────────────────────────
try:
    from findata.data.hybrid_fetcher import (
        HybridDataFetcher,
        _data_status,
        _read_state_file,
        _read_feed_cache,
        clear_live_cache,
        STALE_THRESHOLD_SECONDS,
    )
    _HYBRID_AVAILABLE = True
except Exception as e:
    _HYBRID_AVAILABLE = False
    st.error(f"HybridDataFetcher not available: {e}")


def _status_badge(status: str) -> str:
    return {
        "fresh":       "🟢 Fresh",
        "delayed":     "🟡 Delayed",
        "stale":       "🔴 Stale",
        "unavailable": "⚫ Unavailable",
    }.get(status, f"❓ {status}")


def _age_label(ts_str: str | None) -> str:
    if not ts_str:
        return "never"
    try:
        ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        age = (datetime.now(timezone.utc) - ts).total_seconds()
        if age < 60:
            return f"{int(age)}s ago"
        if age < 3600:
            return f"{int(age/60)}m ago"
        return f"{int(age/3600)}h ago"
    except Exception:
        return ts_str


# ── Feed freshness panel ─────────────────────────────────────────────────────
st.subheader("📡 Feed Freshness")

if _HYBRID_AVAILABLE:
    from datetime import date
    today = date.today().isoformat()
    state   = _read_state_file(today) or {}
    us_feed = _read_feed_cache("us_markets") or {}
    asia_feed = _read_feed_cache("asia_markets") or {}

    state_ts = state.get("last_updated") or state.get("updated_at")
    us_ts    = us_feed.get("fetched_at")
    asia_ts  = asia_feed.get("fetched_at")

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Pipeline State", _status_badge(_data_status(state_ts)))
        st.caption(f"Last run: {_age_label(state_ts)}")
    with col2:
        st.metric("US Markets Cache", _status_badge(_data_status(us_ts)))
        st.caption(f"Last fetch: {_age_label(us_ts)}")
    with col3:
        st.metric("Asia Markets Cache", _status_badge(_data_status(asia_ts)))
        st.caption(f"Last fetch: {_age_label(asia_ts)}")
    with col4:
        st.metric("Stale threshold", f"{STALE_THRESHOLD_SECONDS // 60} min")
        st.caption("After this, live fetch is triggered")

    st.divider()

    # ── Force Refresh ────────────────────────────────────────────────────────
    st.subheader("⚡ Force Live Refresh")
    st.caption(
        "Clears the in-memory live cache and immediately re-fetches indices, "
        "US markets, and USD/INR from yfinance / Alpha Vantage. "
        "**Locked tip levels are not affected.**"
    )

    col_btn, col_note = st.columns([1, 3])
    with col_btn:
        do_refresh = st.button("🔄 Force Live Refresh Now", type="primary")
    with col_note:
        st.info(
            "Alpha Vantage free tier: 25 req/day, 5 req/min. "
            "Use sparingly — yfinance is the primary source, AV is the fallback."
        )

    if do_refresh:
        with st.spinner("Fetching live market data…"):
            fetcher = HybridDataFetcher()
            result = fetcher.force_refresh()
        st.success(f"Refreshed at {result.get('refreshed_at', 'unknown')}")
        col_a, col_b, col_c = st.columns(3)
        col_a.metric("Indices source",    result.get("indices_source", "—"))
        col_b.metric("US markets source", result.get("us_markets_source", "—"))
        col_c.metric("USD/INR source",    result.get("usdinr_source", "—"))

    st.divider()

    # ── Live snapshot preview ────────────────────────────────────────────────
    st.subheader("🏠 Home Snapshot (Hybrid)")

    fetcher = HybridDataFetcher()
    with st.spinner("Loading home snapshot…"):
        home = fetcher.get_home_snapshot()

    h_col1, h_col2, h_col3, h_col4 = st.columns(4)
    nifty     = home.get("nifty", {}) or {}
    bnifty    = home.get("bank_nifty", {}) or {}
    vix       = home.get("india_vix", {}) or {}

    h_col1.metric(
        "Nifty 50",
        f"₹{nifty.get('price', 'N/A'):,.2f}" if nifty.get("price") else "N/A",
        delta=f"{nifty.get('change_pct', 0):+.2f}%" if nifty.get("change_pct") is not None else None,
    )
    h_col2.metric(
        "Bank Nifty",
        f"₹{bnifty.get('price', 'N/A'):,.2f}" if bnifty.get("price") else "N/A",
        delta=f"{bnifty.get('change_pct', 0):+.2f}%" if bnifty.get("change_pct") is not None else None,
    )
    h_col3.metric(
        "India VIX",
        f"{vix.get('price', 'N/A'):.2f}" if vix.get("price") else "N/A",
        delta=f"{vix.get('change_pct', 0):+.2f}%" if vix.get("change_pct") is not None else None,
    )
    h_col4.metric(
        "USD/INR",
        f"₹{home.get('usd_inr', 'N/A')}" if home.get("usd_inr") else "N/A",
    )

    # Freshness badge
    status = home.get("data_status", "unavailable")
    source = home.get("data_source", "cache")
    hybrid = home.get("hybrid_live_fetch", False)

    if hybrid:
        st.success(
            f"✅ **Live fetch triggered** — cache was stale. Data source: `{source}`. "
            f"Status: `{status}`"
        )
    else:
        badge = _status_badge(status)
        if status == "fresh":
            st.success(f"{badge} — served from pipeline cache (source: `{source}`)")
        elif status == "delayed":
            st.warning(f"{badge} — data is {_age_label(state_ts)} old")
        else:
            st.error(f"{badge} — pipeline has not run today yet")

    st.divider()

    # ── Market snapshot preview ──────────────────────────────────────────────
    st.subheader("📈 Market Snapshot (Hybrid)")
    with st.spinner("Loading market snapshot…"):
        market = fetcher.get_market_snapshot()

    us = market.get("us_markets", {}) or {}
    forex = market.get("forex", {}) or {}

    m_cols = st.columns(4)
    for i, (key, label) in enumerate([
        ("sp500", "S&P 500 (SPY)"),
        ("nasdaq", "Nasdaq (QQQ)"),
        ("gold", "Gold (GLD)"),
        ("crude_oil", "Crude Oil (USO)"),
    ]):
        val = us.get(key, {}) or {}
        m_cols[i].metric(
            label,
            f"${val.get('price', 'N/A')}" if val.get("price") else "N/A",
            delta=f"{val.get('change_pct', 0):+.2f}%" if val.get("change_pct") is not None else None,
        )

    mkt_hybrid = market.get("hybrid_live_fetch", False)
    mkt_status = market.get("data_status", "unavailable")
    if mkt_hybrid:
        st.success(f"✅ **Live fetch triggered** — US market data refreshed from `{market.get('data_source')}`")
    else:
        st.info(f"{_status_badge(mkt_status)} — US markets cache")

    st.divider()

    # ── Tips today ───────────────────────────────────────────────────────────
    st.subheader("🎯 Tips Today (Cache-only)")
    st.caption("Locked levels are always served from the pipeline state file — never re-derived live.")
    with st.spinner("Loading tips…"):
        tips = fetcher.get_tips_today()

    t_col1, t_col2, t_col3 = st.columns(3)
    t_col1.metric("Tip count", tips.get("tip_count", 0))
    t_col2.metric("Stage", tips.get("stage", "—"))
    t_col3.metric("Data status", _status_badge(tips.get("data_status", "unavailable")))

    if tips.get("tips"):
        st.json(tips["tips"][:2])  # preview first 2
    else:
        st.info(tips.get("note", "No locked tips yet today."))

    st.divider()

    # ── Architecture diagram ─────────────────────────────────────────────────
    st.subheader("🏗️ How the Hybrid Layer Works")
    st.markdown("""
| Request | Cache fresh? | Action | Locked levels? |
|---------|-------------|--------|---------------|
| `/api/home/snapshot` | ✅ Yes | Return pipeline cache | n/a |
| `/api/home/snapshot` | ❌ Stale | Live-fetch indices via yfinance → AV fallback | n/a |
| `/api/tips/today` | Any | Always from pipeline cache | ✅ Never re-derived |
| `/api/market/snapshot` | ✅ Yes | Return US/Asia feed cache | n/a |
| `/api/market/snapshot` | ❌ Stale | Live-fetch US prices via yfinance → AV fallback | n/a |
| `POST /api/feeds/refresh` | — | Force-clear cache + re-fetch all | ✅ Never touched |
| `GET /api/feeds/freshness` | — | Per-feed staleness report | n/a |

**Rate-limit budget (Alpha Vantage free tier):**
- 25 requests/day, 5 requests/min
- Each full market snapshot uses ~8 AV calls (only on cache miss)
- In-memory cache TTL: 5 minutes (configurable via `HYBRID_LIVE_CACHE_TTL_SECONDS`)
- Staleness threshold: 15 minutes (configurable via `HYBRID_STALE_THRESHOLD_SECONDS`)
    """)

else:
    st.error("HybridDataFetcher module not loaded. Check the logs above.")

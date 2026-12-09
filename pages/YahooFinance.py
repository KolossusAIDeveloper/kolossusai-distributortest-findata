"""
Yahoo Finance Live Market Data — primary market data source.
Fetches real-time prices for Indian indices, US markets, commodities, forex, and ADRs.
No credentials required — uses yfinance (free, public data).

Dhan broker adapter: disabled until DHAN_CLIENT_ID + DHAN_ACCESS_TOKEN are configured.
"""

import sys, os
_app_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _app_root not in sys.path:
    sys.path.insert(0, _app_root)

import time
import streamlit as st
from datetime import datetime, timezone

st.set_page_config(page_title="Yahoo Finance Live Data", page_icon="📊", layout="wide")
st.title("📊 Yahoo Finance — Live Market Data")
st.caption("Primary market data source · No credentials required · Internal use only")

# ── Banner ────────────────────────────────────────────────────────────────────
st.info("📋 **Paper / Internal mode. Not investment advice.** Data sourced from Yahoo Finance via yfinance.")

# ── Force refresh button ──────────────────────────────────────────────────────
col_btn, col_ts = st.columns([2, 8])
with col_btn:
    force = st.button("🔄 Force Refresh", type="primary", use_container_width=True)

# ── Fetch data ────────────────────────────────────────────────────────────────
with st.spinner("Fetching live market data from Yahoo Finance..."):
    try:
        from findata.feeds.yahoo_finance import get_market_snapshot, clear_cache
        if force:
            clear_cache()
        snap = get_market_snapshot(force_refresh=force)
        fetch_ok = True
    except Exception as exc:
        snap = {}
        fetch_ok = False
        st.error(f"Yahoo Finance fetch failed: {exc}")

# ── Status bar ────────────────────────────────────────────────────────────────
status = snap.get("data_status", "unavailable")
last_updated = snap.get("last_updated", "—")
status_color = {"fresh": "🟢", "delayed": "🟡", "stale": "🔴", "unavailable": "⚫"}.get(status, "⚫")
with col_ts:
    st.markdown(f"{status_color} **{status.upper()}** · Last updated: `{last_updated}` · Source: `{snap.get('source', 'yahoo_finance')}`")

if not fetch_ok or not snap:
    st.warning("No data available. Check your internet connection and try again.")
    st.stop()

# ── Indian Indices ────────────────────────────────────────────────────────────
st.subheader("🇮🇳 Indian Indices")
indian = snap.get("indian_indices", {})

INDIAN_LABELS = {
    "NIFTY50": "Nifty 50",
    "BANKNIFTY": "Bank Nifty",
    "SENSEX": "Sensex",
    "INDIA_VIX": "India VIX",
    "NIFTY_IT": "Nifty IT",
    "NIFTY_PHARMA": "Nifty Pharma",
    "NIFTY_AUTO": "Nifty Auto",
    "NIFTY_FMCG": "Nifty FMCG",
    "NIFTY_METAL": "Nifty Metal",
    "NIFTY_REALTY": "Nifty Realty",
    "NIFTY_ENERGY": "Nifty Energy",
    "NIFTY_INFRA": "Nifty Infra",
    "NIFTY_MIDCAP": "Nifty Midcap 50",
}

primary_indices = ["NIFTY50", "BANKNIFTY", "SENSEX", "INDIA_VIX"]
cols = st.columns(len(primary_indices))
for i, key in enumerate(primary_indices):
    entry = indian.get(key, {})
    price = entry.get("price")
    chg = entry.get("change_pct")
    with cols[i]:
        if price:
            delta_str = f"{chg:+.2f}%" if chg is not None else None
            st.metric(
                label=INDIAN_LABELS.get(key, key),
                value=f"{price:,.2f}",
                delta=delta_str,
            )
        else:
            st.metric(label=INDIAN_LABELS.get(key, key), value="N/A")

# Sector indices in a second row
sector_keys = [k for k in INDIAN_LABELS if k not in primary_indices and k in indian]
if sector_keys:
    with st.expander("📊 Sector Indices", expanded=False):
        sec_cols = st.columns(min(len(sector_keys), 6))
        for i, key in enumerate(sector_keys):
            entry = indian.get(key, {})
            price = entry.get("price")
            chg = entry.get("change_pct")
            with sec_cols[i % 6]:
                if price:
                    delta_str = f"{chg:+.2f}%" if chg is not None else None
                    st.metric(label=INDIAN_LABELS.get(key, key), value=f"{price:,.2f}", delta=delta_str)
                else:
                    st.metric(label=INDIAN_LABELS.get(key, key), value="N/A")

st.divider()

# ── US Markets ────────────────────────────────────────────────────────────────
st.subheader("🇺🇸 US Markets")
us = snap.get("us_indices", {})
US_LABELS = {
    "SP500": "S&P 500", "NASDAQ": "Nasdaq", "DOW": "Dow Jones",
    "VIX": "VIX", "US_10Y": "US 10Y Yield %", "DXY": "DXY (Dollar Index)",
}
us_cols = st.columns(len(US_LABELS))
for i, (key, label) in enumerate(US_LABELS.items()):
    entry = us.get(key, {})
    price = entry.get("price")
    chg = entry.get("change_pct")
    with us_cols[i]:
        if price:
            st.metric(label=label, value=f"{price:,.2f}", delta=f"{chg:+.2f}%" if chg is not None else None)
        else:
            st.metric(label=label, value="N/A")

st.divider()

# ── Commodities + Forex ───────────────────────────────────────────────────────
c1, c2 = st.columns(2)

with c1:
    st.subheader("🛢️ Commodities")
    comm = snap.get("commodities", {})
    COMM_LABELS = {"CRUDE_WTI": "Crude Oil WTI", "GOLD": "Gold", "SILVER": "Silver", "COPPER": "Copper"}
    for key, label in COMM_LABELS.items():
        entry = comm.get(key, {})
        price = entry.get("price")
        chg = entry.get("change_pct")
        if price:
            st.metric(label=label, value=f"${price:,.2f}", delta=f"{chg:+.2f}%" if chg is not None else None)
        else:
            st.metric(label=label, value="N/A")

with c2:
    st.subheader("💱 Forex")
    forex = snap.get("forex", {})
    FOREX_LABELS = {"USDINR": "USD/INR", "EURUSD": "EUR/USD", "USDJPY": "USD/JPY", "GBPUSD": "GBP/USD"}
    for key, label in FOREX_LABELS.items():
        entry = forex.get(key, {})
        price = entry.get("price")
        chg = entry.get("change_pct")
        if price:
            st.metric(label=label, value=f"{price:,.4f}", delta=f"{chg:+.4f}" if chg is not None else None)
        else:
            st.metric(label=label, value="N/A")

st.divider()

# ── ADRs ──────────────────────────────────────────────────────────────────────
st.subheader("🏦 Indian ADRs (US-listed)")
adrs = snap.get("adrs", {})
ADR_LABELS = {"INFY": "Infosys (INFY)", "WIT": "Wipro (WIT)", "HDB": "HDFC Bank (HDB)", "IBN": "ICICI Bank (IBN)", "RDY": "Dr. Reddy's (RDY)"}
adr_cols = st.columns(len(ADR_LABELS))
for i, (key, label) in enumerate(ADR_LABELS.items()):
    entry = adrs.get(key, {})
    price = entry.get("price")
    chg = entry.get("change_pct")
    with adr_cols[i]:
        if price:
            st.metric(label=label, value=f"${price:,.2f}", delta=f"{chg:+.2f}%" if chg is not None else None)
        else:
            st.metric(label=label, value="N/A")

st.divider()

# ── Data source info ──────────────────────────────────────────────────────────
with st.expander("ℹ️ Data source & Dhan status"):
    st.markdown("""
**Primary source:** [Yahoo Finance](https://finance.yahoo.com) via `yfinance` — free, no API key required.

**Fallback chain:**
1. Yahoo Finance (yfinance batch download)
2. Alpha Vantage (US/forex only — requires `ALPHA_VANTAGE_KEY` env var, free tier 25 req/day)
3. Stale cache with `data_status: stale` flag

**Dhan broker adapter:** ⏸️ **Disabled** — activate by setting these env vars:
```
DHAN_CLIENT_ID=your_client_id
DHAN_ACCESS_TOKEN=your_access_token
BROKER_ADAPTER=dhan
```
Once set, Dhan will provide live pre-open IEP quotes for Stage 2 level locking.

**ToS reminder:** Yahoo Finance and Alpha Vantage data is for **internal use only**.
Never redistribute raw vendor data externally.
    """)

# ── Auto-refresh ──────────────────────────────────────────────────────────────
st.caption("💡 Data refreshes from cache every 5 min during market hours, 60 min outside.")

"""
Dhan Broker Adapter — test and status page (Phase 1B+).

Lets the analyst verify connectivity, fetch live quotes, pre-open IEP,
and intraday candles from Dhan in real-time, or switch to Mock mode
for offline testing without credentials.

Paper / Internal mode banner shown on all outputs.
"""
from __future__ import annotations

import sys, os
_app_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _app_root not in sys.path:
    sys.path.insert(0, _app_root)


import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

IST = ZoneInfo("Asia/Kolkata")

st.set_page_config(page_title="Dhan Adapter | FinData", page_icon="🔌", layout="wide")

# ── Banner ────────────────────────────────────────────────────────────────────
st.markdown(
    """
    <div style="background:#1a3a1a;border:1px solid #2d6a2d;border-radius:6px;
                padding:8px 16px;margin-bottom:16px;font-size:0.85rem;color:#7ec87e">
    🔒 <b>Paper / Internal mode — Not investment advice.</b>
    Dhan API is used READ-ONLY for market data only. No orders or funds access.
    </div>
    """,
    unsafe_allow_html=True,
)

st.title("🔌 Dhan Broker Adapter")
st.caption("Test live prices, pre-open IEP quotes, and intraday candles from Dhan.")

# ── Sidebar controls ──────────────────────────────────────────────────────────
with st.sidebar:
    st.header("Adapter Settings")

    adapter_mode = st.radio(
        "Mode",
        ["Mock (offline)", "Live (Dhan API)"],
        help=(
            "Mock mode works without credentials and is deterministic. "
            "Live mode requires DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN env vars."
        ),
    )
    use_live = adapter_mode == "Live (Dhan API)"

    st.divider()
    st.subheader("Symbol")
    symbol = st.selectbox(
        "NSE Symbol",
        [
            "RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK",
            "WIPRO", "BHARTIARTL", "LT", "SUNPHARMA", "AXISBANK",
            "KOTAKBANK", "HINDUNILVR", "ITC", "BAJFINANCE", "MARUTI",
            "NESTLEIND", "TITAN", "ULTRACEMCO", "POWERGRID", "ONGC",
            "SBIN", "NTPC", "DRREDDY", "CIPLA", "TATAMOTORS",
        ],
        index=0,
    )

    st.divider()
    st.subheader("Intraday Candles")
    interval = st.selectbox("Interval (minutes)", [1, 5, 15, 25, 60], index=1)
    candle_hours = st.slider("History (hours)", 1, 7, 2)


# ── Credential status ─────────────────────────────────────────────────────────
st.subheader("Credential Status")
client_id = os.environ.get("DHAN_CLIENT_ID", "")
access_token = os.environ.get("DHAN_ACCESS_TOKEN", "")

col1, col2 = st.columns(2)
with col1:
    if client_id:
        st.success(f"✅ DHAN_CLIENT_ID set ({client_id[:4]}...)")
    else:
        st.warning("⚠️ DHAN_CLIENT_ID not set")

with col2:
    if access_token:
        st.success(f"✅ DHAN_ACCESS_TOKEN set ({access_token[:6]}...)")
    else:
        st.warning("⚠️ DHAN_ACCESS_TOKEN not set")

if use_live and (not client_id or not access_token):
    st.error(
        "Live mode requires both DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN. "
        "Set them as environment variables on your host machine, "
        "then restart the app. Switching to Mock mode for safety."
    )
    use_live = False

# ── Load adapter ──────────────────────────────────────────────────────────────
@st.cache_resource
def _get_live_adapter():
    from findata.broker.dhan_broker import DhanBrokerAdapter
    return DhanBrokerAdapter()

@st.cache_resource
def _get_mock_adapter():
    from findata.broker.mock_broker import MockBrokerAdapter
    return MockBrokerAdapter()

adapter = _get_live_adapter() if use_live else _get_mock_adapter()
st.info(f"Active adapter: **{adapter.name()}**")

# ── Health check ──────────────────────────────────────────────────────────────
st.subheader("Health Check")
with st.spinner("Checking adapter health…"):
    health = adapter.health_check()

status = health.get("status", "unknown")
if status == "ok":
    st.success(f"✅ {health}")
elif status == "no_credentials":
    st.warning(f"⚠️ {health}")
else:
    st.error(f"❌ {health}")

st.divider()

# ── Tabs for different data types ─────────────────────────────────────────────
tab_quote, tab_preopen, tab_candles = st.tabs([
    "📊 Live Quote", "🔔 Pre-Open IEP", "🕯️ Intraday Candles"
])

with tab_quote:
    st.subheader(f"Live Quote — {symbol}")
    if st.button("Fetch Live Quote", key="btn_quote"):
        with st.spinner("Fetching…"):
            quotes = adapter.get_quote([symbol])
        if symbol in quotes:
            q = quotes[symbol]
            cols = st.columns(6)
            metrics = [
                ("LTP", f"₹{q.ltp:,.2f}"),
                ("Open", f"₹{q.open:,.2f}"),
                ("High", f"₹{q.high:,.2f}"),
                ("Low", f"₹{q.low:,.2f}"),
                ("Prev Close", f"₹{q.close:,.2f}"),
                ("Volume", f"{q.volume:,}"),
            ]
            for col, (label, val) in zip(cols, metrics):
                col.metric(label, val)

            change = q.ltp - q.close
            change_pct = (change / q.close * 100) if q.close else 0
            tone = "normal" if abs(change_pct) < 0.5 else ("inverse" if change_pct < 0 else "normal")
            st.metric("Change", f"₹{change:+.2f}", f"{change_pct:+.2f}%", delta_color=tone)

            if q.stale:
                st.warning("⚠️ Data is stale — feed may be unavailable.")
            st.caption(f"Source: {q.source} | Timestamp: {q.timestamp}")
        else:
            st.error(f"No quote returned for {symbol}.")

with tab_preopen:
    st.subheader(f"Pre-Open IEP — {symbol}")
    st.caption("Pre-open session runs 9:00–9:08 AM IST. IEP is the Indicative Equilibrium Price.")
    if st.button("Fetch Pre-Open IEP", key="btn_preopen"):
        with st.spinner("Fetching…"):
            pquotes = adapter.get_preopen_quotes([symbol])
        if symbol in pquotes:
            pq = pquotes[symbol]
            if pq.valid and pq.iep:
                cols = st.columns(4)
                cols[0].metric("IEP", f"₹{pq.iep:,.2f}")
                cols[1].metric("IEP Volume", f"{pq.iep_volume or 0:,}")
                cols[2].metric("Buy Qty", f"{pq.total_buy_qty or 0:,}")
                cols[3].metric("Sell Qty", f"{pq.total_sell_qty or 0:,}")
                st.success("✅ Valid IEP — Stage 2 can lock levels from this price.")
            else:
                st.error(
                    "❌ IEP not available or invalid. "
                    "Stage 2 will fall back to the 9:15 AM open price for this stock."
                )
            st.caption(f"Source: {pq.source} | Timestamp: {pq.timestamp} | Valid: {pq.valid}")
        else:
            st.error(f"No pre-open quote returned for {symbol}.")

with tab_candles:
    st.subheader(f"Intraday Candles — {symbol} ({interval}-min)")
    now_ist = datetime.now(IST)
    to_dt = now_ist
    from_dt = now_ist - timedelta(hours=candle_hours)
    st.caption(
        f"Range: {from_dt.strftime('%Y-%m-%d %H:%M IST')} → "
        f"{to_dt.strftime('%H:%M IST')} | "
        f"Interval: {interval} min"
    )

    if st.button("Fetch Candles", key="btn_candles"):
        with st.spinner("Fetching candles…"):
            df = adapter.get_intraday_candles(symbol, interval, from_dt, to_dt)

        if df is not None and not df.empty:
            st.success(f"✅ {len(df)} candles returned.")

            # Summary metrics
            last = df.iloc[-1]
            first = df.iloc[0]
            cols = st.columns(5)
            cols[0].metric("Bars", len(df))
            cols[1].metric("First Open", f"₹{first['open']:,.2f}")
            cols[2].metric("Last Close", f"₹{last['close']:,.2f}")
            cols[3].metric("Session High", f"₹{df['high'].max():,.2f}")
            cols[4].metric("Session Low", f"₹{df['low'].min():,.2f}")

            # Price chart using native Streamlit
            chart_df = df.set_index("datetime")[["close", "open", "high", "low"]]
            st.line_chart(chart_df[["close"]], height=250)

            # Volume bars
            vol_df = df.set_index("datetime")[["volume"]]
            st.bar_chart(vol_df, height=150)

            # Raw data table
            with st.expander("Raw candle data"):
                display_df = df.copy()
                display_df["datetime"] = display_df["datetime"].astype(str)
                st.dataframe(display_df, use_container_width=True)
        else:
            st.error(
                "No candles returned. "
                "During market hours (9:15–15:30 IST) live candles will be available. "
                "In Mock mode, synthetic data is always returned."
            )

st.divider()

# ── Setup instructions ────────────────────────────────────────────────────────
with st.expander("⚙️ Setup — How to activate live mode"):
    st.markdown("""
    **1. Get your Dhan API credentials**
    - Log in at [dhanhq.co](https://dhanhq.co/developer)
    - Create an app → note your **Client ID** and **Access Token**
    - Request **read-only / market-data** scopes only. Never enable order/trade scope.

    **2. Set environment variables on your host machine**
    ```bash
    export DHAN_CLIENT_ID=your_client_id_here
    export DHAN_ACCESS_TOKEN=your_access_token_here
    export BROKER_ADAPTER=dhan
    ```

    **3. Restart the app / pipeline**
    ```bash
    streamlit run app.py          # UI
    python -m findata.flows.pipeline --stage full  # Pipeline
    ```

    **Important:**
    - Never hard-code credentials in source files
    - Credentials are READ-ONLY — the adapter never places orders, accesses funds, or reads portfolio data
    - The adapter defaults to Mock mode if credentials are absent, so the pipeline always has a safe fallback
    """)

with st.expander("📋 Supported symbols (static map)"):
    from findata.broker.dhan_broker import _STATIC_SECURITY_IDS
    sid_df = pd.DataFrame(
        [{"Symbol": k, "Dhan Security ID": v} for k, v in sorted(_STATIC_SECURITY_IDS.items())]
    )
    st.dataframe(sid_df, use_container_width=True, hide_index=True)
    st.caption(
        f"{len(_STATIC_SECURITY_IDS)} symbols in static map. "
        "Unknown symbols are looked up from the Dhan instruments CSV at runtime."
    )

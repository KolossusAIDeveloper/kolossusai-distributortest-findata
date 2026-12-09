"""
Phase 1B-AV — Alpha Vantage Feed Demo
Live at: sidebar → 📡 13 AlphaVantage
"""

import sys, os
_app_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _app_root not in sys.path:
    sys.path.insert(0, _app_root)

import os
from datetime import date
from pathlib import Path

import streamlit as st

st.set_page_config(page_title="Alpha Vantage Feed", page_icon="📡", layout="wide")

st.title("📡 Alpha Vantage Feed")
st.caption("Phase 1B-AV · Paper / Internal mode. Not investment advice.")

# ── Credential status ────────────────────────────────────────────────────────
# Default to the project's free-tier key; override via env var if a different key is needed
DEFAULT_AV_KEY = "A4QHBD0U1QU4053H"
api_key = os.environ.get("ALPHA_VANTAGE_KEY", DEFAULT_AV_KEY).strip()
if not api_key:
    api_key = DEFAULT_AV_KEY
key_set = True  # always enabled — default key is always available

col1, col2, col3 = st.columns(3)
with col1:
    st.success("✅ ALPHA_VANTAGE_KEY ready")
with col2:
    st.info("Free tier: 25 req/day · 5 req/min")
with col3:
    st.info("Rate-limit delay: 12.5 s between calls")

st.divider()

# ── Tabs ─────────────────────────────────────────────────────────────────────
tab_us, tab_forex, tab_single, tab_info = st.tabs(
    ["🇺🇸 US Quotes", "💱 Forex", "🔎 Single Symbol", "ℹ️ Limitations"]
)

import tempfile
# Use /tmp for cache — works on any cloud server regardless of working directory
cache_dir = Path(tempfile.gettempdir()) / "findata_av_cache"
try:
    cache_dir.mkdir(parents=True, exist_ok=True)
except OSError:
    cache_dir = Path("/tmp/findata_av_cache")
    cache_dir.mkdir(parents=True, exist_ok=True)

try:
    from findata.feeds.alpha_vantage import AlphaVantageAdapter, AV_US_SYMBOLS, AV_FOREX_SYMBOLS, AV_LIMITATIONS
    av = AlphaVantageAdapter(cache_dir=cache_dir)
    # Inject the key explicitly so the adapter is always enabled
    av.api_key = api_key
    ADAPTER_OK = True
except Exception as _av_err:
    ADAPTER_OK = False
    st.error(f"⚠️ AlphaVantage adapter failed to load: {_av_err}")
    # Still show the page structure — don't stop entirely
    st.info("The Alpha Vantage adapter could not initialise. Check that the `requests` package is installed.")
    st.stop()

# ── US Quotes tab ─────────────────────────────────────────────────────────────
with tab_us:
    st.subheader("US Equities / ETFs / ADRs via Alpha Vantage GLOBAL_QUOTE")
    st.caption(
        "Symbols covered: SPY (S&P proxy), QQQ (Nasdaq proxy), DIA (Dow proxy), "
        "sector ETFs (XLK/XLF/XLE/XLV/XLI/XLB), commodities (USO/GLD/SLV), "
        "Indian ADRs (INFY/WIT/HDB/IBN/RDY)."
    )

    if st.button("▶ Fetch US Quotes", disabled=not key_set, key="btn_us"):
        with st.spinner("Fetching from Alpha Vantage (12.5 s delay between symbols)…"):
            result = av.get_us_quotes(as_of=date.today())

        quotes = result.get("quotes", {})
        errors = result.get("errors", {})

        st.metric("Fetched", result.get("fetch_count", 0))
        st.metric("Errors", result.get("error_count", 0))

        if quotes:
            rows = []
            for key, q in quotes.items():
                rows.append({
                    "Symbol": key,
                    "AV Ticker": q.get("ticker", ""),
                    "Close": q.get("close", ""),
                    "Prev Close": q.get("prev_close", ""),
                    "Change %": q.get("change_pct", ""),
                    "Date": q.get("date", ""),
                })
            st.dataframe(rows, use_container_width=True)

        if errors:
            with st.expander(f"⚠️ {len(errors)} errors / limitations"):
                for k, v in errors.items():
                    st.write(f"**{k}**: {v}")
    else:
        st.info("Click ▶ Fetch US Quotes to pull live data from Alpha Vantage.")
        st.caption("Note: each symbol call takes ~12.5 s due to free-tier rate limit (5 req/min).")

    try:
        remaining = av.daily_requests_remaining()
    except Exception:
        remaining = 25
    st.metric("Requests remaining today", remaining, help="Free tier cap: 25/day")

# ── Forex tab ─────────────────────────────────────────────────────────────────
with tab_forex:
    st.subheader("Forex via Alpha Vantage FX_DAILY")
    st.caption("USD/INR, EUR/USD, USD/JPY — daily close from FX_DAILY endpoint.")

    if st.button("▶ Fetch Forex", disabled=not key_set, key="btn_fx"):
        with st.spinner("Fetching forex from Alpha Vantage…"):
            result = av.get_forex_quotes(as_of=date.today())

        quotes = result.get("quotes", {})
        errors = result.get("errors", {})

        if quotes:
            rows = []
            for key, q in quotes.items():
                rows.append({
                    "Pair": key,
                    "Close": q.get("close", ""),
                    "Prev Close": q.get("prev_close", ""),
                    "Change %": q.get("change_pct", ""),
                    "Date": q.get("date", ""),
                })
            st.dataframe(rows, use_container_width=True)
        if errors:
            for k, v in errors.items():
                st.error(f"{k}: {v}")
    else:
        st.info("Click ▶ Fetch Forex to pull USD/INR, EUR/USD, USD/JPY.")

# ── Single symbol tab ─────────────────────────────────────────────────────────
with tab_single:
    st.subheader("Single Symbol — GLOBAL_QUOTE")
    sym = st.text_input("Enter AV symbol (e.g. RELIANCE.BSE, INFY, AAPL)", value="INFY")

    if st.button("▶ Fetch Quote", disabled=not key_set, key="btn_single"):
        if sym.strip():
            with st.spinner(f"Fetching {sym}…"):
                quote, err = av.get_quote(sym.strip().upper())
            if err:
                st.error(f"Error: {err}")
            else:
                st.json(quote)
        else:
            st.warning("Enter a symbol first.")

# ── Limitations tab ───────────────────────────────────────────────────────────
with tab_info:
    st.subheader("Alpha Vantage Free Tier — Limitations & Mapping Notes")

    st.markdown("""
**What AV free tier covers well:**
- US equities, ETFs, and ADRs via `GLOBAL_QUOTE`
- Forex pairs (USD/INR, EUR/USD, USD/JPY) via `FX_DAILY`

**What AV free tier does NOT cover (use yfinance as primary):**
""")
    rows = [{"Symbol": k, "Limitation": v} for k, v in AV_LIMITATIONS.items()]
    st.dataframe(rows, use_container_width=True)

    st.markdown("""
**Rate limits (free tier):**
- 5 requests / minute → adapter enforces 12.5 s delay
- 25 requests / day → adapter tracks and warns when cap is near

**Proxy symbols used (not exact indices):**
| FinData Key | AV Symbol | Note |
|-------------|-----------|------|
| SP500 | SPY | S&P 500 ETF proxy |
| NASDAQ | QQQ | Nasdaq 100 ETF proxy |
| DOW | DIA | Dow Jones ETF proxy |
| VIX | VXX | VIX short-term futures ETF proxy |
| CRUDE_WTI | USO | WTI crude ETF proxy |
| GOLD | GLD | Gold ETF proxy |

**Fallback wiring:**
1. `USMarketsFeed._fetch_live()` calls yfinance first
2. For any symbol yfinance misses → fills from Alpha Vantage
3. `AsiaMarketsFeed._fetch_live()` uses AV for FOREX symbols if yfinance fails

**ToS reminder:** Alpha Vantage data is for internal/personal use only. Never redistribute raw data.
""")
    try:
        _rem = av.daily_requests_remaining()
    except Exception:
        _rem = 25
    st.info(f"Daily requests used today: {25 - _rem} / 25  ({_rem} remaining)")

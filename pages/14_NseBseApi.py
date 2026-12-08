"""
Phase 1B+ — nse-bse-api Fallback Adapter
Streamlit test and status page for the nse-bse-api Node.js service bridge.
"""
import os
import streamlit as st

st.set_page_config(page_title="nse-bse-api Fallback", page_icon="🔗", layout="wide")

st.title("🔗 nse-bse-api Fallback Adapter")
st.caption("NSE-BSE API Node.js service — used as fallback when primary feeds fail")

st.info(
    "**Paper / Internal mode. Not for redistribution.**  "
    "Data from nse-bse-api is for private internal testing only per its MIT licence and NSE/BSE data policies.",
    icon="🔒",
)

# ── Service status ─────────────────────────────────────────────────────────────
st.header("Service Status")

base_url = os.environ.get("NSE_BSE_API_URL", "http://localhost:3100")
st.code(f"NSE_BSE_API_URL = {base_url}", language="bash")

from findata.feeds.nse_bse_api import NseBseApiAdapter
adapter = NseBseApiAdapter()
available = adapter.is_available()

col1, col2, col3 = st.columns(3)
col1.metric("Service", "🟢 Online" if available else "🔴 Offline", delta=base_url)
col2.metric("Mode", "Live" if available else "Stub fallback")
col3.metric("Source", "nse-bse-api (npm)")

if not available:
    st.warning(
        f"The nse-bse-api Node.js service is not reachable at **{base_url}**.  \n"
        "It runs automatically in Docker (started by `entrypoint.sh`).  \n"
        "For local testing: `cd nse_bse_service && npm install && node index.js`",
        icon="⚠️",
    )

# ── Fallback chain diagram ─────────────────────────────────────────────────────
st.header("Fallback Chain")
st.markdown("""
| Feed | Primary | Fallback 1 | Fallback 2 (nse-bse-api) | Last resort |
|------|---------|-----------|--------------------------|------------|
| **Announcements** | NSE website | BSE API | ✅ nse-bse-api `/nse/announcements` | Stale cache |
| **Pre-open IEP** | Dhan API | — | ✅ nse-bse-api `/nse/preopen` | 9:15 open proxy |
| **Corporate Actions** | NSE archive CSV | — | ✅ nse-bse-api `/nse/corporate_actions` | Stale cache |
| **Bhavcopy** | NSE archive | — | ✅ nse-bse-api `/nse/bhavcopy` | Halt + alert |
""")

# ── Live tests ─────────────────────────────────────────────────────────────────
st.header("Live Tests")

SYMBOLS = ["RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK",
           "WIPRO", "BHARTIARTL", "LT", "AXISBANK", "SBIN"]

tabs = st.tabs(["NSE Quote", "Pre-Open IEP", "Announcements", "Corporate Actions", "BSE Quote"])

with tabs[0]:
    st.subheader("NSE Quote")
    sym = st.selectbox("Symbol", SYMBOLS, key="nse_q_sym")
    if st.button("Fetch NSE Quote", disabled=not available):
        with st.spinner("Fetching…"):
            result = adapter.get_quote(sym)
        if result["ok"] and result["data"]:
            st.success(f"Source: {result['source']}")
            st.json(result["data"])
        else:
            st.error(f"Error: {result.get('error', 'Unknown')}")
    if not available:
        st.info("Service offline — showing mock response structure")
        st.json({"ok": False, "stale": True, "source": "nse_bse_api",
                 "error": "Service not reachable", "data": None})

with tabs[1]:
    st.subheader("Pre-Open IEP (nse-bse-api fallback)")
    key = st.selectbox("Pre-open key", ["NIFTY", "BANKNIFTY", "FO"] + SYMBOLS, key="preopen_key")
    if st.button("Fetch Pre-Open", disabled=not available):
        with st.spinner("Fetching…"):
            result = adapter.get_preopen(key)
        if result["ok"] and result["data"]:
            st.success(f"Source: {result['source']}")
            raw = result["data"]
            if isinstance(raw, dict) and "data" in raw:
                items = raw["data"][:10]
                st.dataframe(items)
            else:
                st.json(raw)
        else:
            st.error(f"Error: {result.get('error', 'Unknown')}")

with tabs[2]:
    st.subheader("Announcements")
    sym2 = st.selectbox("Symbol (blank = all)", [""] + SYMBOLS, key="ann_sym")
    if st.button("Fetch Announcements", disabled=not available):
        with st.spinner("Fetching…"):
            result = adapter.get_announcements(sym2 or None)
        if result["ok"] and result["data"]:
            st.success(f"Source: {result['source']}")
            data = result["data"]
            if isinstance(data, list):
                st.write(f"{len(data)} announcements")
                st.json(data[:5])
            else:
                st.json(data)
        else:
            st.error(f"Error: {result.get('error', 'Unknown')}")

with tabs[3]:
    st.subheader("Corporate Actions")
    sym3 = st.selectbox("Symbol", SYMBOLS, key="ca_sym")
    if st.button("Fetch Corporate Actions", disabled=not available):
        with st.spinner("Fetching…"):
            result = adapter.get_corporate_actions(sym3)
        if result["ok"] and result["data"]:
            st.success(f"Source: {result['source']}")
            st.json(result["data"])
        else:
            st.error(f"Error: {result.get('error', 'Unknown')}")

with tabs[4]:
    st.subheader("BSE Quote (by NSE symbol)")
    sym4 = st.selectbox("Symbol", list(adapter.NSE_TO_BSE_SCRIPCODE.keys())[:10], key="bse_sym")  # type: ignore[attr-defined]
    if st.button("Fetch BSE Quote", disabled=not available):
        with st.spinner("Fetching…"):
            result = adapter.get_bse_quote_by_symbol(sym4)
        if result["ok"] and result["data"]:
            st.success(f"Source: {result['source']}")
            st.json(result["data"])
        else:
            st.error(f"Error: {result.get('error', 'Unknown')}")

# ── Setup instructions ─────────────────────────────────────────────────────────
with st.expander("🛠 Setup Instructions"):
    st.markdown(f"""
### How nse-bse-api is integrated

The service runs as a **Node.js sidecar** inside the Docker container, started by `entrypoint.sh`:

```bash
# entrypoint.sh (runs at container startup)
cd /app/nse_bse_service && npm install && node index.js &
sleep 5   # wait for Node to start
exec streamlit run app.py ...
```

The Python adapter calls it at: `{base_url}`

### Environment variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `NSE_BSE_API_URL` | `http://localhost:3100` | Base URL of the Node service |
| `NSE_BSE_SERVICE_PORT` | `3100` | Port the Node service listens on |
| `NSE_BSE_API_TIMEOUT` | `10` | HTTP timeout in seconds |

### Endpoints exposed by the Node service

```
GET /health
GET /nse/quote?symbol=RELIANCE
GET /nse/market_status
GET /nse/preopen?key=NIFTY
GET /nse/option_chain?symbol=NIFTY
GET /nse/historical?symbol=RELIANCE&from=YYYY-MM-DD&to=YYYY-MM-DD
GET /nse/announcements?symbol=RELIANCE
GET /nse/corporate_actions?symbol=RELIANCE&from=YYYY-MM-DD&to=YYYY-MM-DD
GET /nse/bhavcopy?date=YYYY-MM-DD
GET /bse/quote?scripcode=500325
GET /bse/gainers
GET /bse/losers
GET /bse/announcements?symbol=RELIANCE
```
""")

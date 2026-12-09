"""
FinData — Phase 1B: US/Asia Feeds, Broker Adapter, Holiday Calendar,
Circuit Breaker, Prefect Scheduling.

Builds on Phase 1A storage, mock adapter, NSE EOD ingest, audit log.
"""

import json
import os
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

# ─── Page config ────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="FinData — Phase 1B",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─── Theme persistence via localStorage ─────────────────────────────────────
THEME_KEY = "findata-theme"
_THEME_JS = f"""
<script>
(function() {{
    const KEY = '{THEME_KEY}';
    function applyTheme(theme) {{
        document.documentElement.setAttribute('data-theme', theme);
        const root = document.documentElement;
        if (theme === 'dark') {{
            root.style.setProperty('--bg', '#0e1117');
            root.style.setProperty('--surface', '#1a1d27');
            root.style.setProperty('--text', '#fafafa');
            root.style.setProperty('--muted', '#888');
            root.style.setProperty('--accent', '#00d4aa');
            root.style.setProperty('--border', '#2d3148');
            root.style.setProperty('--pass', '#00c853');
            root.style.setProperty('--fail', '#ff4444');
            root.style.setProperty('--warn', '#ffaa00');
        }} else {{
            root.style.setProperty('--bg', '#ffffff');
            root.style.setProperty('--surface', '#f5f7fa');
            root.style.setProperty('--text', '#1a1a2e');
            root.style.setProperty('--muted', '#555');
            root.style.setProperty('--accent', '#0066cc');
            root.style.setProperty('--border', '#dde3ed');
            root.style.setProperty('--pass', '#00843d');
            root.style.setProperty('--fail', '#cc0000');
            root.style.setProperty('--warn', '#bb6600');
        }}
    }}
    const saved = localStorage.getItem(KEY);
    const sysPref = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
    const theme = saved || sysPref || 'dark';
    applyTheme(theme);

    window._findata_setTheme = function(t) {{
        localStorage.setItem(KEY, t);
        applyTheme(t);
    }};
}})();
</script>
"""
components.html(_THEME_JS, height=0)

# Theme state
if "theme" not in st.session_state:
    st.session_state["theme"] = "dark"

# ─── CSS ────────────────────────────────────────────────────────────────────
_CSS = """
<style>
/* Base overrides that work in both themes */
.stApp { font-family: 'Inter', 'Segoe UI', sans-serif; }

.banner {
    background: #1a3a2a;
    border: 1px solid #00c853;
    border-radius: 8px;
    padding: 10px 16px;
    color: #00c853;
    font-size: 13px;
    font-weight: 600;
    margin-bottom: 12px;
    display: flex;
    align-items: center;
    gap: 8px;
}
.banner-warn {
    background: #2a1a00;
    border-color: #ffaa00;
    color: #ffaa00;
}

.metric-card {
    background: rgba(0,0,0,0.15);
    border: 1px solid rgba(255,255,255,0.08);
    border-radius: 10px;
    padding: 14px 18px;
    text-align: center;
}
.metric-card .label { font-size: 11px; color: #888; text-transform: uppercase; letter-spacing: .5px; }
.metric-card .value { font-size: 22px; font-weight: 700; margin-top: 4px; }

.schema-block {
    background: #0d1117;
    border: 1px solid #2d3148;
    border-radius: 8px;
    padding: 14px 18px;
    font-family: 'JetBrains Mono', 'Fira Code', monospace;
    font-size: 12px;
    line-height: 1.6;
    color: #c9d1d9;
    overflow-x: auto;
}

.status-pass { color: #00c853; font-weight: 600; }
.status-fail { color: #ff4444; font-weight: 600; }
.status-warn { color: #ffaa00; font-weight: 600; }
.status-skip { color: #888; }

.phase-badge {
    display: inline-block;
    background: linear-gradient(135deg, #0066cc, #00d4aa);
    color: white;
    font-size: 11px;
    font-weight: 700;
    padding: 3px 10px;
    border-radius: 20px;
    letter-spacing: 0.5px;
}

.tip-banner {
    background: #1a1d27;
    border-left: 4px solid #ffaa00;
    padding: 10px 16px;
    border-radius: 0 8px 8px 0;
    color: #ffaa00;
    font-size: 12px;
    margin: 8px 0;
}
</style>
"""
st.markdown(_CSS, unsafe_allow_html=True)

# ─── Header ─────────────────────────────────────────────────────────────────
col_title, col_theme = st.columns([8, 1])
with col_title:
    st.markdown(
        '<h1 style="margin:0;font-size:28px;font-weight:800;">📊 FinData</h1>'
        '<p style="margin:0;color:#888;font-size:13px;">NSE Intraday Stock Ideas System &nbsp;'
        '<span class="phase-badge">PHASE 1A</span></p>',
        unsafe_allow_html=True,
    )
with col_theme:
    theme_label = "☀️ Light" if st.session_state["theme"] == "dark" else "🌙 Dark"
    if st.button(theme_label, key="theme_toggle"):
        new_theme = "light" if st.session_state["theme"] == "dark" else "dark"
        st.session_state["theme"] = new_theme
        components.html(
            f"<script>window._findata_setTheme && window._findata_setTheme('{new_theme}');</script>",
            height=0,
        )

# Compliance banners
st.markdown(
    '<div class="banner">🔒 Paper / Internal mode. Not investment advice. '
    'Private testing only — not visible outside the team.</div>',
    unsafe_allow_html=True,
)
st.markdown(
    '<div class="banner banner-warn">⚠️ Intraday trading carries a high risk of loss. '
    'No tip is guaranteed. This system is in Phase 1A — data infrastructure only.</div>',
    unsafe_allow_html=True,
)

# ─── Sidebar ─────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### Navigation")
    section = st.radio(
        "",
        [
            "🏗️ Architecture Overview",
            "💾 Storage Layer Demo",
            "🔄 Mock Ingest Runner",
            "📋 Audit Log Viewer",
            "🔍 Sanity Check Report",
        ],
        label_visibility="collapsed",
    )
    st.markdown("---")
    st.markdown("**Phase 1A** delivers:")
    st.markdown("""
- Folder structure & config
- Storage layer (Parquet + JSON state + JSONL audit)
- Mock replay adapter
- NSE EOD ingest pipeline
- Split/bonus price adjuster
- Sanity checks & circuit breaker
- Hash-chained tamper-evident audit log
    """)
    st.markdown("---")
    st.caption("FinData v1.0.0-phase1a")

# ─── Import findata modules ───────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent))
from findata.storage.file_store import FileStore
from findata.adapters.mock_adapter import MockAdapter
from findata.ingest.nse_eod import NSEEODIngestor
from findata.adjust.price_adjust import PriceAdjuster
from findata.checks.sanity import SanityChecker

# Shared temp store (session-scoped, written to /tmp for the demo)
DEMO_DIR = Path("/tmp/findata_demo")
DATA_DIR = DEMO_DIR / "data"

@st.cache_resource
def get_store():
    store = FileStore(
        base_dir=str(DEMO_DIR / "data"),
        state_dir=str(DEMO_DIR / "state"),
        audit_log=str(DEMO_DIR / "logs" / "audit.jsonl"),
    )
    return store


# ══════════════════════════════════════════════════════════════════════════════
#  SECTION 1: Architecture Overview
# ══════════════════════════════════════════════════════════════════════════════
if section == "🏗️ Architecture Overview":
    st.header("Phase 1A — Architecture Overview")

    st.markdown("""
Phase 1A establishes the **data foundation** that every later phase depends on.
No scoring, no tips, no live data — just rock-solid ingestion, storage, and audit.
""")

    tab1, tab2, tab3, tab4 = st.tabs([
        "📁 Folder Structure", "🗄️ Parquet Schemas", "📄 State File", "📝 Audit Record",
    ])
    # Phase 1B tabs are in the Phase 1B section below

    with tab1:
        st.markdown("#### Project folder layout")
        st.code("""
findata-project/
├── app.py                      # Streamlit demo (Phase 1A)
├── config/
│   └── config.yaml             # All tuneable parameters (no hard-coding)
├── findata/
│   ├── storage/
│   │   └── file_store.py       # Storage interface (swap to DB later)
│   ├── adapters/
│   │   ├── base.py             # Abstract adapter interface
│   │   └── mock_adapter.py     # Offline replay adapter
│   ├── ingest/
│   │   └── nse_eod.py          # Evening EOD ingest orchestrator
│   ├── adjust/
│   │   └── price_adjust.py     # Split/bonus price adjuster (not div-adjusted)
│   ├── checks/
│   │   └── sanity.py           # Circuit breaker / completeness checks
│   └── audit/
│       └── verify.py           # `verify_audit_log` CLI command
├── data/                       # Parquet cache (append-only, partitioned by date)
│   ├── bhavcopy/date=YYYY-MM-DD/part0.parquet
│   ├── fo_bhavcopy/date=YYYY-MM-DD/part0.parquet
│   ├── fii_dii/date=YYYY-MM-DD/part0.parquet
│   ├── participant_oi/...
│   ├── bulk_block/...
│   ├── corporate_actions/...
│   ├── ban_list/...
│   └── asm_gsm/...
├── state/
│   └── YYYY-MM-DD.json         # Daily runtime state (atomic writes + file lock)
├── logs/
│   └── audit.jsonl             # Hash-chained append-only audit log
├── tests/
│   └── test_core.py
└── requirements.txt
""", language="")

    with tab2:
        st.markdown("#### Parquet schemas")
        col1, col2 = st.columns(2)
        with col1:
            st.markdown("**bhavcopy** (equity EOD)")
            st.markdown("""
| Column | Type | Notes |
|---|---|---|
| SYMBOL | string | NSE ticker |
| SERIES | string | EQ, BE, BL… |
| OPEN | float64 | Raw open price |
| HIGH | float64 | Raw high |
| LOW | float64 | Raw low |
| CLOSE | float64 | Raw close |
| PREV_CLOSE | float64 | Previous close |
| VOLUME | int64 | Trade volume |
| TRADES | int64 | No. of trades |
| TURNOVER | float64 | INR turnover |
| DELIVERY_QTY | int64 | Delivery qty |
| DELIVERY_PCT | float64 | % delivery |
| SECTOR | string | Sector label |
| TRADE_DATE | string | YYYY-MM-DD |
""")

            st.markdown("**fii_dii**")
            st.markdown("""
| Column | Type | Notes |
|---|---|---|
| CATEGORY | string | FII / DII |
| BUY_VALUE_CR | float64 | INR crores |
| SELL_VALUE_CR | float64 | INR crores |
| NET_VALUE_CR | float64 | Buy − Sell |
| TRADE_DATE | string | YYYY-MM-DD |
""")

        with col2:
            st.markdown("**corporate_actions**")
            st.markdown("""
| Column | Type | Notes |
|---|---|---|
| SYMBOL | string | NSE ticker |
| ACTION_TYPE | string | SPLIT/BONUS/DIV/RIGHTS |
| EX_DATE | string | Ex-date |
| RATIO_FROM | float | e.g. 1 |
| RATIO_TO | float | e.g. 2 (for 1:2 split) |
| RATIO_BONUS | float | e.g. 1 (for 1:1 bonus) |
| RECORD_DATE | string | Record date |
""")

            st.markdown("**fo_bhavcopy** (futures)")
            st.markdown("""
| Column | Type | Notes |
|---|---|---|
| SYMBOL | string | NSE ticker |
| EXPIRY_DT | string | Contract expiry |
| OPEN_INT | int64 | Open interest |
| CHG_IN_OI | int64 | OI change |
| PREV_OI | int64 | Previous OI |
| CLOSE | float64 | Futures close |
| PREV_CLOSE | float64 | Prev close |
| TRADE_DATE | string | YYYY-MM-DD |
""")

    with tab3:
        st.markdown("#### Daily state file — `state/YYYY-MM-DD.json`")
        st.markdown("Written with **atomic rename** + **file lock**. Survives restarts at any time.")
        example_state = {
            "trade_date": "2026-12-08",
            "pipeline_stage": "pre_market_watchlist_published",
            "circuit_breaker": {
                "morning_check_passed": True,
                "halt": False,
                "checked_at": "2026-12-08T02:40:00Z"
            },
            "candidates": [
                {"symbol": "RELIANCE", "score": 0.72, "modules_agree": 4},
                {"symbol": "TCS", "score": 0.65, "modules_agree": 3},
            ],
            "analyst_approvals": {
                "RELIANCE": {"approved": True, "analyst": "analyst_1", "at": "2026-12-08T03:12:00Z"},
                "TCS": {"approved": False, "reason": "earnings tomorrow", "at": "2026-12-08T03:14:00Z"},
            },
            "watchlist": ["RELIANCE"],
            "locked_levels": {
                "RELIANCE": {
                    "entry": 2820.5,
                    "stop_loss": 2795.0,
                    "target1": 2862.0,
                    "target2": 2904.5,
                    "risk_reward": 2.4,
                    "iep_used": 2812.0,
                    "locked_at": "2026-12-08T03:41:00Z"
                }
            },
            "kill_switch": False,
            "emergency_cancels": [],
            "_last_updated": "2026-12-08T03:41:05Z"
        }
        st.code(json.dumps(example_state, indent=2), language="json")

    with tab4:
        st.markdown("#### Audit log record — `logs/audit.jsonl`")
        st.markdown("**Hash-chained append-only JSONL.** Every record stores `sha256` of the previous line.")
        example_records = [
            {
                "seq": 1,
                "timestamp": "2026-12-07T12:30:00Z",
                "event": "eod_ingest",
                "trade_date": "2026-12-07",
                "adapter": "MockAdapter",
                "datasets_ok": ["bhavcopy", "fo_bhavcopy", "fii_dii"],
                "datasets_failed": [],
                "prev_hash": "0000000000000000000000000000000000000000000000000000000000000000",
                "hash": "a3f9b2e4c1d8..."
            },
            {
                "seq": 2,
                "timestamp": "2026-12-08T02:40:00Z",
                "event": "sanity_check",
                "trade_date": "2026-12-08",
                "halt": False,
                "fail_count": 0,
                "warn_count": 1,
                "prev_hash": "a3f9b2e4c1d8...",
                "hash": "7c2d4e9f1b3a..."
            },
            {
                "seq": 3,
                "timestamp": "2026-12-08T03:12:00Z",
                "event": "analyst_approval",
                "symbol": "RELIANCE",
                "approved": True,
                "analyst": "analyst_1",
                "reason": "Strong FII + technical breakout",
                "prev_hash": "7c2d4e9f1b3a...",
                "hash": "5e8a3c7d2f1b..."
            }
        ]
        for rec in example_records:
            st.code(json.dumps(rec), language="json")

        st.info("Run `python -m findata.audit.verify` to check the full chain integrity.")


# ══════════════════════════════════════════════════════════════════════════════
#  SECTION 2: Storage Layer Demo
# ══════════════════════════════════════════════════════════════════════════════
elif section == "💾 Storage Layer Demo":
    st.header("Storage Layer Demo")
    store = get_store()

    st.markdown("""
The storage layer is behind a single `FileStore` interface.
All business logic goes through it — swap the backend later without touching other modules.
""")

    col1, col2 = st.columns(2)
    with col1:
        st.markdown("#### Write & Read Parquet")
        demo_date = st.date_input("Demo trade date", value=date(2026, 12, 6))
        if st.button("Write sample bhavcopy Parquet"):
            adapter = MockAdapter()
            df, meta = adapter.fetch_bhavcopy(demo_date)
            try:
                store.write_parquet("bhavcopy", demo_date, df)
                st.success(f"Written {len(df)} rows to bhavcopy/{demo_date}")
            except FileExistsError:
                st.warning(f"Already cached for {demo_date} — use correction API to overwrite")

        if st.button("Read bhavcopy Parquet"):
            df = store.read_parquet("bhavcopy", demo_date)
            if df is not None:
                st.dataframe(df.head(10), use_container_width=True)
            else:
                st.warning("No data for that date — write it first.")

    with col2:
        st.markdown("#### Atomic State File")
        state_date = st.date_input("State date", value=date(2026, 12, 8), key="state_date")
        if st.button("Write demo state"):
            store.write_state(state_date, {
                "trade_date": str(state_date),
                "pipeline_stage": "initialized",
                "kill_switch": False,
                "candidates": [],
                "watchlist": [],
            })
            st.success(f"State written for {state_date}")

        if st.button("Read state"):
            s = store.read_state(state_date)
            if s:
                st.json(s)
            else:
                st.warning("No state for that date — write it first.")

    st.markdown("---")
    st.markdown("#### Audit Log — Append a test record")
    if st.button("Append audit record"):
        store.append_audit({
            "event": "storage_layer_demo",
            "message": "Test record from Storage Layer Demo section",
        })
        st.success("Record appended. Check Audit Log Viewer.")


# ══════════════════════════════════════════════════════════════════════════════
#  SECTION 3: Mock Ingest Runner
# ══════════════════════════════════════════════════════════════════════════════
elif section == "🔄 Mock Ingest Runner":
    st.header("Mock Ingest Runner")
    store = get_store()

    st.markdown("""
Run the full NSE EOD ingest pipeline using the **mock adapter** (no live data needed).
The mock generates deterministic synthetic data seeded by date — same date = same data, every time.
""")

    col1, col2 = st.columns([2, 1])
    with col1:
        ingest_start = st.date_input("From date", value=date(2026, 12, 2))
        ingest_end = st.date_input("To date", value=date(2026, 12, 6))
    with col2:
        force = st.checkbox("Force re-ingest (overwrite cache)", value=False)
        st.caption("Normally skips already-cached dates.")

    if st.button("🚀 Run Mock Ingest", type="primary"):
        adapter = MockAdapter()
        ingestor = NSEEODIngestor(adapter, store)

        progress = st.progress(0)
        status_box = st.empty()
        all_results = []

        from datetime import timedelta
        days = [(ingest_start + timedelta(days=i))
                for i in range((ingest_end - ingest_start).days + 1)
                if (ingest_start + timedelta(days=i)).weekday() < 5]

        for i, d in enumerate(days):
            status_box.info(f"Ingesting {d.isoformat()}…")
            result = ingestor.ingest_date(d, force=force)
            all_results.append(result)
            progress.progress((i + 1) / len(days))

        status_box.success(f"Ingest complete — {len(days)} dates processed.")
        progress.empty()

        # Summary table
        rows = []
        for r in all_results:
            for ds, v in r["results"].items():
                rows.append({
                    "Date": r["date"],
                    "Dataset": ds,
                    "Status": v.get("status", "?"),
                    "Rows": v.get("rows", "—"),
                    "Source": v.get("source", "—"),
                })
        df_summary = pd.DataFrame(rows)

        def color_status(val):
            if val == "ok": return "background-color: #0d2a1a; color: #00c853"
            if val == "error": return "background-color: #2a0d0d; color: #ff4444"
            if val == "skipped": return "color: #888"
            return ""

        st.dataframe(
            df_summary.style.applymap(color_status, subset=["Status"]),
            use_container_width=True, height=400
        )

        # Show sample bhavcopy for most recent date
        latest = max(r["date"] for r in all_results)
        df_bhav = store.read_parquet("bhavcopy", date.fromisoformat(latest))
        if df_bhav is not None:
            st.markdown(f"#### Sample bhavcopy — {latest}")
            st.dataframe(df_bhav, use_container_width=True)

    # Price adjustment demo
    st.markdown("---")
    st.markdown("#### Split/Bonus Price Adjustment Demo")
    st.markdown("""
The adjuster applies **split and bonus** factors only — NOT dividend-adjusted.
Yahoo Finance's `Adj Close` distorts pivots and ATR; we apply our own factors from NSE corporate actions.
""")

    col1, col2 = st.columns(2)
    with col1:
        adj_sym = st.selectbox("Symbol", ["RELIANCE", "TCS", "INFY", "HDFCBANK", "SBIN"])
        action_type = st.selectbox("Simulate corporate action", ["SPLIT 1:2", "BONUS 1:1", "BONUS 1:2", "None"])

    with col2:
        base_price = st.number_input("Base price (raw)", value=2800.0, step=50.0)

    if st.button("Calculate adjusted price"):
        from findata.adjust.price_adjust import PriceAdjuster
        import pandas as pd
        from datetime import date

        # Build a fake corporate action
        actions_data = []
        adj_date = date(2026, 11, 1)
        if action_type == "SPLIT 1:2":
            actions_data.append({
                "SYMBOL": adj_sym, "ACTION_TYPE": "SPLIT",
                "EX_DATE": "2026-11-15", "RATIO_FROM": 1, "RATIO_TO": 2, "RATIO_BONUS": 0,
                "RECORD_DATE": "2026-11-17"
            })
        elif action_type == "BONUS 1:1":
            actions_data.append({
                "SYMBOL": adj_sym, "ACTION_TYPE": "BONUS",
                "EX_DATE": "2026-11-15", "RATIO_FROM": 1, "RATIO_TO": 1, "RATIO_BONUS": 1,
                "RECORD_DATE": "2026-11-17"
            })
        elif action_type == "BONUS 1:2":
            actions_data.append({
                "SYMBOL": adj_sym, "ACTION_TYPE": "BONUS",
                "EX_DATE": "2026-11-15", "RATIO_FROM": 1, "RATIO_TO": 1, "RATIO_BONUS": 2,
                "RECORD_DATE": "2026-11-17"
            })

        corp_df = pd.DataFrame(actions_data) if actions_data else pd.DataFrame()
        adjuster = PriceAdjuster(corp_df)

        # As-of date before the corporate action
        factor = adjuster.compute_factor(adj_sym, date(2026, 10, 1))
        adj_price = round(base_price * factor, 2)

        col1, col2, col3 = st.columns(3)
        col1.metric("Raw price", f"₹{base_price:,.2f}")
        col2.metric("Adjustment factor", f"{factor:.4f}")
        col3.metric("Adjusted price", f"₹{adj_price:,.2f}",
                    delta=f"{adj_price - base_price:+.2f}")

        if actions_data:
            st.info(f"**{action_type}** on 2026-11-15: historical price on 2026-10-01 "
                    f"is adjusted by factor {factor:.4f} → ₹{adj_price:,.2f}")
        else:
            st.info("No corporate action — factor = 1.0, price unchanged.")


# ══════════════════════════════════════════════════════════════════════════════
#  SECTION 4: Audit Log Viewer
# ══════════════════════════════════════════════════════════════════════════════
elif section == "📋 Audit Log Viewer":
    st.header("Audit Log Viewer")
    store = get_store()

    st.markdown("""
The audit log is **append-only JSONL** with a **SHA-256 hash chain**.
Every record stores the hash of the previous record.
`verify_audit_log` checks the entire chain — a mismatch means tampering or corruption.
""")

    col1, col2 = st.columns([3, 1])
    with col2:
        if st.button("🔐 Verify Hash Chain", type="primary"):
            result = store.verify_audit_log()
            if result["valid"]:
                st.success(f"✓ Chain VALID — {result['total_records']} records verified")
            else:
                st.error(f"✗ Chain INVALID — broken at seq {result['broken_at_seq']}")
                for err in result["errors"][:5]:
                    st.code(json.dumps(err))

        if st.button("Add test record"):
            store.append_audit({
                "event": "manual_test",
                "message": "Manual audit record from UI",
                "demo": True,
            })
            st.success("Record appended")

    records = store.read_audit_log()
    with col1:
        st.markdown(f"**{len(records)} records** in audit log")

    if not records:
        st.info("No audit records yet. Run the Mock Ingest or use the Storage Layer Demo to generate records.")
    else:
        df_audit = pd.DataFrame(records)
        display_cols = [c for c in ["seq", "timestamp", "event", "trade_date", "hash"] if c in df_audit.columns]
        st.dataframe(df_audit[display_cols] if display_cols else df_audit,
                     use_container_width=True, height=300)

        st.markdown("#### Raw records (last 5)")
        for rec in records[-5:]:
            with st.expander(f"seq {rec.get('seq','?')} — {rec.get('event','?')} — {rec.get('timestamp','?')}"):
                st.code(json.dumps(rec, indent=2), language="json")


# ══════════════════════════════════════════════════════════════════════════════
#  SECTION 5: Sanity Check Report
# ══════════════════════════════════════════════════════════════════════════════
elif section == "🔍 Sanity Check Report":
    st.header("Sanity Check Report — Circuit Breaker")
    store = get_store()

    st.markdown("""
The circuit breaker runs **twice per trading day**:
1. After evening ingest (completeness check #1)
2. At **8:10 AM IST** before scoring (critical gate — HALT if any critical check fails)

If any CRITICAL check fails: **pipeline halts, nothing is published, analyst is alerted.**
""")

    check_date = st.date_input("Run checks for date", value=date(2026, 12, 4))

    col1, col2 = st.columns([2, 1])
    with col1:
        run_ingest_first = st.checkbox("Ingest mock data first (if not cached)", value=True)
    with col2:
        if st.button("▶ Run Circuit Breaker", type="primary"):
            if run_ingest_first:
                adapter = MockAdapter()
                ingestor = NSEEODIngestor(adapter, store)
                ingestor.ingest_date(check_date, force=False)

            checker = SanityChecker(store)
            result = checker.run(check_date)

            # Summary banner
            if result["halt"]:
                st.error(f"🚨 CIRCUIT BREAKER TRIPPED — {result['fail_count']} critical failures. DO NOT PUBLISH.")
            elif result["warn_count"] > 0:
                st.warning(f"⚠️ Checks passed with {result['warn_count']} warnings. Review before publishing.")
            else:
                st.success(f"✅ All checks passed — pipeline can proceed.")

            # Metrics
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Total checks", result["total_checks"])
            m2.metric("Passed", result["passed_count"], delta=None)
            m3.metric("Warnings", result["warn_count"])
            m4.metric("Failures", result["fail_count"],
                      delta="HALT" if result["halt"] else None,
                      delta_color="inverse" if result["halt"] else "normal")

            # Checks table
            check_rows = []
            for c in result["checks"]:
                icon = {"PASS": "✅", "FAIL": "❌", "WARN": "⚠️"}.get(c["status"], "❓")
                check_rows.append({
                    "Check": c["name"],
                    "Status": f"{icon} {c['status']}",
                    "Critical": "🔴" if c.get("critical") else "⚪",
                    "Detail": c.get("detail", ""),
                })
            st.dataframe(pd.DataFrame(check_rows), use_container_width=True, height=400)

    # Open questions
    st.markdown("---")
    st.markdown("#### Open Questions & Assumptions for Phase 1A")
    st.markdown("""
| # | Question | Status |
|---|---|---|
| 1 | Which broker API for live prices & pre-open quotes? (needed before Phase 1B) | ⏳ Open |
| 2 | Which source for historical intraday candles? Cost? Years of history? (needed before Phase 2B) | ⏳ Open |
| 3 | How will delisted-stock history be sourced? (survivorship bias — needed before Phase 2B) | ⏳ Open |
| 4 | Paid consensus-estimates feed in budget? (needed before Phase 3) | ⏳ Open |
| 5 | SEBI RA registration requirements — confirm with SEBI-registered lawyer | ⏳ Open |
| 6 | NSE bhavcopy URL is unofficial and unstable — fallback to Yahoo for prototyping | ✅ Assumed |
| 7 | Dividend-adjusted prices (Yahoo Adj Close) are NOT used — only split/bonus | ✅ Implemented |
| 8 | Delisted stocks NOT included in Phase 1A universe (flagged, not silently ignored) | ✅ Noted |
""")

# ══════════════════════════════════════════════════════════════════════════════
# PHASE 1B — US/Asia Feeds, Broker Adapter, Holiday Calendar, Circuit Breaker
# ══════════════════════════════════════════════════════════════════════════════
st.markdown("---")
st.markdown("## Phase 1B — External Feeds, Broker Adapter, Schedules")
import os as _os
_pipeline_mock = _os.environ.get("PIPELINE_MOCK", "false").lower() == "true"
_live_badge = "🟡 Mock mode (PIPELINE_MOCK=true)" if _pipeline_mock else "🟢 Live mode — yfinance + Alpha Vantage"
st.markdown(f'<div class="banner">⚡ Paper / Internal mode — Feeds: {_live_badge}</div>', unsafe_allow_html=True)

from findata.feeds.feed_manager import FeedManager
from findata.broker.mock_broker import MockBrokerAdapter
from findata.calendars.holiday_calendar import HolidayCalendar, day_status
from findata.checks.circuit_breaker import CircuitBreaker

p1b_tab1, p1b_tab2, p1b_tab3, p1b_tab4, p1b_tab5 = st.tabs([
    "🌍 US & Asia Feeds", "🏦 Broker Adapter", "📅 Holiday Calendar",
    "🚦 Full Circuit Breaker", "⚙️ Prefect Schedule"
])

# ── Phase 1B Tab 1: US & Asia Feeds ─────────────────────────────────────────
with p1b_tab1:
    st.markdown("#### Market Data Feeds")
    if _pipeline_mock:
        st.info("Mock mode (PIPELINE_MOCK=true) — data is synthetic. Set PIPELINE_MOCK=false for live yfinance data.")
    else:
        st.success("Live mode — fetching real data from yfinance + Alpha Vantage.")

    feed_date = st.date_input("Feed date", value=date.today(), key="feed_date_1b")
    feed_mgr = FeedManager(cache_dir=DATA_DIR / "feeds", use_mock=_pipeline_mock)

    col_us, col_asia = st.columns(2)

    with col_us:
        st.markdown("**🇺🇸 US Markets (2:30 AM IST fetch)**")
        us_result = feed_mgr.fetch_us(feed_date)
        status_icon = "✅" if us_result.success else "❌"
        stale_flag = " ⚠️ STALE" if us_result.stale else ""
        cache_flag = " 💾 cached" if us_result.cache_hit else ""
        st.caption(f"{status_icon} Source: `{us_result.source}`{stale_flag}{cache_flag}")

        if us_result.data and "quotes" in us_result.data:
            quotes = us_result.data["quotes"]
            rows = []
            for key, q in sorted(quotes.items()):
                if isinstance(q, dict) and q.get("close") is not None:
                    chg = q.get("change_pct", 0)
                    arrow = "▲" if chg >= 0 else "▼"
                    color = "green" if chg >= 0 else "red"
                    rows.append({
                        "Symbol": key,
                        "Ticker": q.get("ticker", ""),
                        "Close": q.get("close", ""),
                        "Chg %": f"{chg:+.2f}%",
                    })
            if rows:
                df_us = pd.DataFrame(rows)
                st.dataframe(df_us, use_container_width=True, hide_index=True)

    with col_asia:
        st.markdown("**🌏 Asia / Gift Nifty / USD-INR (5:30–7:30 AM IST fetch)**")
        asia_result = feed_mgr.fetch_asia(feed_date)
        status_icon = "✅" if asia_result.success else "❌"
        stale_flag = " ⚠️ STALE" if asia_result.stale else ""
        gift_avail = asia_result.data.get("gift_nifty_available", False) if asia_result.data else False
        gift_flag = " ✅ Gift Nifty available" if gift_avail else " ⚠️ Gift Nifty delayed/unavailable"
        st.caption(f"{status_icon} Source: `{asia_result.source}`{stale_flag} |{gift_flag}")

        if asia_result.data and "quotes" in asia_result.data:
            quotes = asia_result.data["quotes"]
            rows = []
            for key, q in sorted(quotes.items()):
                if isinstance(q, dict):
                    close = q.get("close")
                    chg = q.get("change_pct")
                    rows.append({
                        "Symbol": key,
                        "Close": close if close is not None else "N/A",
                        "Chg %": f"{chg:+.2f}%" if chg is not None else "N/A",
                        "Note": q.get("note", ""),
                    })
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    st.markdown("---")
    st.markdown("**Indian sector ↔ global asset mapping** (used by scoring engine)")
    mapping_rows = [
        ["Nasdaq / XLK / INFY / WIT", "IT & Tech"],
        ["XLF / HDB / IBN", "Banks & NBFCs"],
        ["XLV / RDY", "Pharma"],
        ["Crude WTI", "ONGC, OMCs, Paints, Airlines"],
        ["Gold / Silver", "Jewellers"],
        ["Copper / Aluminium", "Steel & Metals"],
        ["US 10Y Yield / DXY", "Banks, NBFCs, IT exporters, Pharma exporters"],
        ["India VIX", "Broad market regime"],
        ["USD/INR", "IT exporters, Pharma, Auto"],
        ["Gift Nifty / SGX proxy", "Nifty 50 gap-up / gap-down direction"],
    ]
    st.dataframe(pd.DataFrame(mapping_rows, columns=["Global Asset / ADR", "Indian Sector Proxy"]),
                 use_container_width=True, hide_index=True)

# ── Phase 1B Tab 2: Broker Adapter ──────────────────────────────────────────
with p1b_tab2:
    st.markdown("#### Broker Read-Only Adapter")
    st.info("Active adapter: **MockBrokerAdapter** (offline). Set `BROKER_ADAPTER=kite|dhan|upstox|angel` env var to switch. Only READ-ONLY market-data scopes are requested.")

    broker = MockBrokerAdapter()
    st.markdown(f"**Adapter:** `{broker.name()}`")
    hc = broker.health_check()
    st.json(hc)

    st.markdown("---")
    st.markdown("**Live Quotes (mock)**")
    symbols_input = st.text_input("Symbols (comma-separated)", "RELIANCE,INFY,TCS,HDFCBANK,ICICIBANK", key="broker_syms")
    symbols = [s.strip().upper() for s in symbols_input.split(",") if s.strip()]
    if st.button("Fetch Quotes", key="fetch_quotes_btn"):
        quotes = broker.get_quote(symbols)
        rows = []
        for sym, q in quotes.items():
            rows.append({
                "Symbol": q.symbol,
                "LTP": q.ltp,
                "Open": q.open,
                "High": q.high,
                "Low": q.low,
                "Prev Close": q.close,
                "Volume": f"{q.volume:,}",
                "Stale": "⚠️" if q.stale else "✅",
            })
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    st.markdown("---")
    st.markdown("**Pre-Open IEP Quotes (mock — simulates 9:00–9:08 AM window)**")
    if st.button("Fetch IEP Quotes", key="fetch_iep_btn"):
        iep_quotes = broker.get_preopen_quotes(symbols)
        rows = []
        for sym, q in iep_quotes.items():
            rows.append({
                "Symbol": q.symbol,
                "IEP": q.iep,
                "IEP Volume": f"{q.iep_volume:,}" if q.iep_volume else "N/A",
                "Buy Qty": f"{q.total_buy_qty:,}" if q.total_buy_qty else "N/A",
                "Sell Qty": f"{q.total_sell_qty:,}" if q.total_sell_qty else "N/A",
                "Valid": "✅" if q.valid else "❌ INVALID — fallback to 9:15 open",
                "Source": q.source,
            })
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        st.caption("⚠️ Fail-closed rule: if IEP is missing/invalid, Stage 2 falls back to 9:15 open price.")

    st.markdown("---")
    st.markdown("**Available Broker Adapters**")
    adapters_info = [
        {"Adapter": "MockBrokerAdapter", "Status": "✅ Active (offline)", "Requires": "Nothing", "Scopes": "N/A"},
        {"Adapter": "KiteBrokerAdapter", "Status": "🔧 Stub (ready to wire)", "Requires": "KITE_API_KEY, KITE_ACCESS_TOKEN", "Scopes": "market-data only"},
        {"Adapter": "DhanBrokerAdapter", "Status": "📋 Planned", "Requires": "DHAN_CLIENT_ID, DHAN_ACCESS_TOKEN", "Scopes": "market-data only"},
        {"Adapter": "UpstoxBrokerAdapter", "Status": "📋 Planned", "Requires": "UPSTOX_API_KEY, UPSTOX_SECRET", "Scopes": "market-data only"},
    ]
    st.dataframe(pd.DataFrame(adapters_info), use_container_width=True, hide_index=True)

# ── Phase 1B Tab 3: Holiday Calendar ────────────────────────────────────────
with p1b_tab3:
    st.markdown("#### Market Holiday Calendar")
    cal = HolidayCalendar()

    cal_col1, cal_col2 = st.columns(2)
    with cal_col1:
        check_d = st.date_input("Check date", value=date.today(), key="cal_date_1b")
    with cal_col2:
        st.markdown("")

    status = day_status(check_d)
    india_ok = status["india_trading"]
    us_ok = status["us_trading"]
    action = status["action"]

    st.markdown(f"""
| Field | Value |
|---|---|
| Date | {check_d} |
| India (NSE) | {"✅ Trading day" if india_ok else f"❌ Holiday: {status['india_holiday_name']}"} |
| US (NYSE) | {"✅ Trading day" if us_ok else "⚠️ US holiday"} |
| Pipeline action | `{action}` |
""")

    if action == "HALT_NO_PUBLISH":
        st.error("🚨 Indian market holiday — pipeline will HALT. Nothing published today.")
    elif action == "PUBLISH_US_UNAVAILABLE":
        st.warning("⚠️ US holiday — US module unavailable. Weights redistributed. Fewer tips expected.")
    else:
        st.success("✅ Normal trading day — all modules active.")

    st.markdown("---")
    st.markdown("**Upcoming Indian holidays (2026)**")
    from findata.calendars.holiday_calendar import NSE_HOLIDAYS_2026
    holiday_rows = sorted([{"Date": d.isoformat(), "Day": d.strftime("%A"), "Exchange": "NSE"} for d in NSE_HOLIDAYS_2026],
                          key=lambda x: x["Date"])
    st.dataframe(pd.DataFrame(holiday_rows), use_container_width=True, hide_index=True)

# ── Phase 1B Tab 4: Full Circuit Breaker ────────────────────────────────────
with p1b_tab4:
    st.markdown("#### Full Circuit Breaker — Phase 1B")
    st.info("Phase 1B circuit breaker checks: Indian holiday, US holiday, NSE dataset sanity, US feed, Asia feed.")

    cb_date = st.date_input("Trade date", value=date.today(), key="cb_date_1b")

    cb_col1, cb_col2 = st.columns([1, 3])
    with cb_col1:
        run_cb_btn = st.button("▶ Run Full Circuit Breaker", type="primary", key="run_cb_1b")
    with cb_col2:
        run_ingest_first_1b = st.checkbox("Run mock ingest first (populate NSE data)", value=True, key="ingest_first_1b")

    if run_cb_btn:
        if run_ingest_first_1b:
            from findata.adapters.mock_adapter import MockAdapter
            from findata.ingest.nse_eod import NSEEODIngestor
            adapter = MockAdapter()
            ingestor = NSEEODIngestor(adapter, store)
            ingestor.ingest_date(cb_date, force=False)

        feed_mgr_cb = FeedManager(cache_dir=DATA_DIR / "feeds", use_mock=_pipeline_mock)
        cb_runner = CircuitBreaker(store=store, feed_manager=feed_mgr_cb)
        cb_result = cb_runner.run(cb_date)

        # Decision banner
        decision = cb_result.decision
        if decision == "HALT":
            st.error(f"🚨 CIRCUIT BREAKER HALT — {cb_result.to_dict()['fail_count']} critical failure(s). DO NOT PUBLISH.")
        elif decision == "WARN":
            st.warning(f"⚠️ WARN — {cb_result.to_dict()['warn_count']} warnings. Review before publishing.")
        else:
            st.success("✅ PASS — All feeds and datasets healthy. Pipeline can proceed.")

        # Metrics row
        d = cb_result.to_dict()
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Decision", decision)
        m2.metric("Pass", d["pass_count"])
        m3.metric("Warn", d["warn_count"])
        m4.metric("Fail", d["fail_count"])

        # Checks table
        rows_cb = []
        for c in cb_result.checks:
            icon = {"PASS": "✅", "FAIL": "❌", "WARN": "⚠️"}.get(c["status"], "❓")
            rows_cb.append({
                "Check": c["name"],
                "Status": f"{icon} {c['status']}",
                "Critical": "🔴" if c.get("critical") else "⚪",
                "Detail": c.get("detail", ""),
            })
        st.dataframe(pd.DataFrame(rows_cb), use_container_width=True, hide_index=True)

# ── Phase 1B Tab 5: Prefect Schedule ────────────────────────────────────────
with p1b_tab5:
    st.markdown("#### Prefect Scheduling")
    st.info("Flows are defined in `findata/flows/pipeline.py`. Run directly with `python -m findata.flows.pipeline --flow <name>` or deploy to Prefect Cloud.")

    st.markdown("""
**Three daily flows (IST):**

| Flow | IST Time | UTC Cron | Purpose |
|------|----------|----------|---------|
| `evening_ingest` | ~6:00 PM | `30 12 * * 1-5` | NSE EOD data download + sanity check #1 |
| `us_data_fetch` | ~2:30 AM | `0 21 * * 1-5` | US market close data (S&P, Nasdaq, VIX, ADRs, commodities) |
| `morning_run` | ~8:10 AM | `40 2 * * 1-5` | Asia feeds + Gift Nifty + full circuit breaker (gate for publishing) |

**Failure handling:**
- Each task has 2–3 retries with exponential back-off (30s → 90s → 270s)
- If circuit breaker **HALTs**: state file updated, alert logged, Prefect flow marked FAILED
- All runs logged to `logs/flows.log` and the tamper-evident audit log
- Alert email stub: set `ALERT_EMAIL` env var to activate

**Deploy commands (after `pip install prefect`):**
""")
    st.code("""
# Deploy all three flows
prefect deploy findata/flows/pipeline.py:evening_ingest --cron "30 12 * * 1-5" --name evening-ingest
prefect deploy findata/flows/pipeline.py:us_data_fetch  --cron "0 21 * * 1-5"  --name us-data-fetch
prefect deploy findata/flows/pipeline.py:morning_run    --cron "40 2 * * 1-5"  --name morning-run

# Or run directly (no Prefect server needed):
python -m findata.flows.pipeline --flow evening_ingest --date 2026-12-08
python -m findata.flows.pipeline --flow us_data_fetch  --date 2026-12-08
python -m findata.flows.pipeline --flow morning_run    --date 2026-12-08 --live
""", language="bash")

    st.markdown("**Run a flow in-browser (mock mode):**")
    flow_choice = st.selectbox("Select flow", ["evening_ingest", "us_data_fetch", "morning_run"], key="flow_choice_1b")
    flow_date = st.date_input("Flow date", value=date.today(), key="flow_date_1b")

    if st.button("▶ Run Flow (mock)", key="run_flow_btn_1b"):
        import importlib
        from findata.flows.pipeline import evening_ingest, us_data_fetch, morning_run

        if flow_choice == "evening_ingest":
            # Pre-populate NSE data for mock run
            from findata.adapters.mock_adapter import MockAdapter
            from findata.ingest.nse_eod import NSEEODIngestor
            NSEEODIngestor(MockAdapter(), store).ingest_date(flow_date, force=False)
            result = evening_ingest(trade_date=flow_date, use_mock=True)
        elif flow_choice == "us_data_fetch":
            result = us_data_fetch(trade_date=flow_date, use_mock=True)
        else:
            # Pre-populate NSE data
            from findata.adapters.mock_adapter import MockAdapter
            from findata.ingest.nse_eod import NSEEODIngestor
            NSEEODIngestor(MockAdapter(), store).ingest_date(flow_date, force=False)
            try:
                result = morning_run(trade_date=flow_date, use_mock=True)
            except RuntimeError as e:
                st.error(f"Flow HALTED: {e}")
                result = {"error": str(e)}

        st.success("Flow completed.")
        st.json(result if isinstance(result, dict) else {"result": str(result)})

# ════════════════════════════════════════════════════════════════════════════════
# PHASE 2A — Technical & Derivatives Scoring
# ════════════════════════════════════════════════════════════════════════════════

st.markdown("---")
st.markdown("## 🔬 Phase 2A — Technical & Derivatives Scoring Engine")
st.caption("Weights: Technicals 30% · Derivatives 25% · News/Events 25% (Phase 3) · US/Global 20% (Phase 3)")

from findata.adapters.mock_adapter import MockAdapter as _MA2A, MOCK_SYMBOLS as _SYMS2A
from findata.scoring import score_stock
from findata.scoring.technical import classic_pivots, camarilla_pivots

# ── Controls ─────────────────────────────────────────────────────────────────
col_sym, col_days, col_btn = st.columns([2, 2, 1])
with col_sym:
    selected_sym_2a = st.selectbox("Symbol", _SYMS2A, key="sym_2a")
with col_days:
    history_days_2a = st.slider("History days", 20, 90, 60, key="hist_2a",
                                 help="Days of mock bhavcopy history to generate")
with col_btn:
    st.markdown("<div style='margin-top:28px'>", unsafe_allow_html=True)
    run_2a = st.button("▶ Score", key="run_2a_btn", type="primary")
    st.markdown("</div>", unsafe_allow_html=True)

if run_2a:
    adapter_2a = _MA2A()
    base_date_2a = date.today() - timedelta(days=history_days_2a)

    with st.spinner(f"Generating {history_days_2a} days of mock data for {selected_sym_2a}…"):
        frames_2a = []
        for i in range(history_days_2a + 1):
            d = base_date_2a + timedelta(days=i)
            df_day, _ = adapter_2a.fetch_bhavcopy(d)
            frames_2a.append(df_day)
        bhavcopy_hist = pd.concat(frames_2a, ignore_index=True)

        trade_date_2a = base_date_2a + timedelta(days=history_days_2a)
        fo_df_2a, _ = adapter_2a.fetch_fo_bhavcopy(trade_date_2a)
        ban_df_2a, _ = adapter_2a.fetch_ban_list(trade_date_2a)
        poi_df_2a, _ = adapter_2a.fetch_participant_oi(trade_date_2a)
        ban_list_2a = ban_df_2a["SYMBOL"].tolist() if not ban_df_2a.empty else []

    data_2a = {
        "bhavcopy_history": bhavcopy_hist,
        "fo_bhavcopy": fo_df_2a,
        "ban_list": ban_list_2a,
        "participant_oi": poi_df_2a,
    }
    result_2a = score_stock(selected_sym_2a, data_2a)

    # ── Summary metrics ───────────────────────────────────────────────────────
    if selected_sym_2a in ban_list_2a:
        st.error(f"⛔ {selected_sym_2a} is on the F&O BAN LIST — excluded from all tips today.")
    else:
        composite = result_2a.get("composite")
        tech_score = result_2a.get("technicals")
        deriv_score = result_2a.get("derivatives")

        c1, c2, c3 = st.columns(3)
        c1.metric("Composite Score", f"{composite:+.3f}" if composite is not None else "N/A",
                  help="Weighted average of available modules")
        c2.metric("Technicals (30%)", f"{tech_score:+.3f}" if tech_score is not None else "N/A")
        c3.metric("Derivatives (25%)", f"{deriv_score:+.3f}" if deriv_score is not None else "N/A")

        if composite is not None:
            if composite >= 0.3:
                st.success(f"✅ **BULLISH** — composite {composite:+.3f} (above +0.30 threshold)")
            elif composite <= -0.3:
                st.warning(f"⚠️ **AVOID TODAY** — composite {composite:+.3f} (below −0.30)")
            else:
                st.info(f"ℹ️ **NEUTRAL / WATCHLIST** — composite {composite:+.3f}")

    p2a_tab1, p2a_tab2, p2a_tab3 = st.tabs([
        "📐 Pivot Levels & Technicals",
        "📊 Derivatives & OI",
        "🔍 Raw Score Detail",
    ])

    # ── Tab 1: Pivot Levels & Technicals ────────────────────────────────────
    with p2a_tab1:
        tech_detail = result_2a["details"].get("technicals", {})

        if "error" in tech_detail:
            st.error(f"Technical module error: {tech_detail['error']}")
        else:
            st.markdown("#### Classic Pivot Levels (previous session H/L/C)")
            pivot_rows = {
                "Level": ["R2 (Strong Resistance)", "R1 (Resistance)", "Pivot (P)", "S1 (Support)", "S2 (Strong Support)"],
                "Classic (₹)": [
                    tech_detail.get("pivot_R2", "—"),
                    tech_detail.get("pivot_R1", "—"),
                    tech_detail.get("pivot_P", "—"),
                    tech_detail.get("pivot_S1", "—"),
                    tech_detail.get("pivot_S2", "—"),
                ],
            }
            st.dataframe(pd.DataFrame(pivot_rows), use_container_width=True, hide_index=True)

            st.markdown("#### Camarilla Levels (intraday S/R)")
            cam_rows = {
                "Level": ["H4 (Break-out resistance)", "H3 (Key resistance)", "L3 (Key support)", "L4 (Break-down support)"],
                "Camarilla (₹)": [
                    tech_detail.get("cam_H4", "—"),
                    tech_detail.get("cam_H3", "—"),
                    tech_detail.get("cam_L3", "—"),
                    tech_detail.get("cam_L4", "—"),
                ],
            }
            st.dataframe(pd.DataFrame(cam_rows), use_container_width=True, hide_index=True)

            st.markdown("#### Technical Signals")
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("ATR (14-day)", f"₹{tech_detail.get('atr_14', '—')}")
            vol_ratio = tech_detail.get("volume_ratio")
            m2.metric("Volume Ratio", f"{vol_ratio:.2f}x" if vol_ratio else "—",
                      delta="Above avg" if vol_ratio and vol_ratio > 1.1
                      else ("Below avg" if vol_ratio and vol_ratio < 0.9 else None))
            del_ratio = tech_detail.get("delivery_ratio")
            m3.metric("Delivery Ratio", f"{del_ratio:.2f}x" if del_ratio else "—")
            close_pos = tech_detail.get("close_position_pct")
            m4.metric("Close in Range", f"{close_pos:.0f}%" if close_pos is not None else "—",
                      help="0% = closed at day low, 100% = closed at day high")

            trend = tech_detail.get("trend_direction", "unknown")
            sma50 = tech_detail.get("sma_50")
            trend_icon = {"uptrend": "🟢", "downtrend": "🔴", "neutral": "🟡"}.get(trend, "⚪")
            st.markdown(
                f"**Higher-timeframe trend (50-day SMA):** {trend_icon} `{trend.upper()}`"
                + (f"  —  SMA50 = ₹{sma50}" if sma50 else "  —  (need 50+ days for SMA50)")
            )
            if tech_detail.get("trend_veto"):
                st.warning("⚠️ Trend veto applied: price >2% below SMA50. Score capped at −0.30.")

    # ── Tab 2: Derivatives & OI ───────────────────────────────────────────────
    with p2a_tab2:
        deriv_detail = result_2a["details"].get("derivatives", {})

        if deriv_detail.get("banned"):
            st.error("⛔ Stock is on F&O ban list — derivatives module returned None.")
        elif "error" in deriv_detail:
            st.error(f"Derivatives module error: {deriv_detail['error']}")
        else:
            st.markdown("#### OI Buildup / Unwinding Signal")
            oi_signal = deriv_detail.get("oi_signal", "—")
            signal_icon = {
                "Long Buildup": "🟢",
                "Short Covering": "🔵",
                "Flat / No Signal": "⚪",
                "Long Unwinding": "🟠",
                "Short Buildup": "🔴",
            }.get(oi_signal, "⚪")
            st.markdown(f"### {signal_icon} {oi_signal}")

            oi_c1, oi_c2, oi_c3 = st.columns(3)
            oi_c1.metric("Open Interest", f"{deriv_detail.get('total_oi', 0):,.0f}")
            oi_c2.metric("OI Change", f"{deriv_detail.get('oi_change', 0):+,.0f}")
            oi_c3.metric("OI Chg %", f"{deriv_detail.get('oi_chg_pct', 0):+.2f}%")

            price_chg = deriv_detail.get("price_chg_pct")
            if price_chg is not None:
                st.metric("Price Change %", f"{price_chg:+.2f}%")

            st.markdown("#### FII Futures Positioning (Index Level)")
            pcr_signal = deriv_detail.get("pcr_signal", "—")
            pcr_val = deriv_detail.get("pcr_proxy")
            fii_long = deriv_detail.get("fii_long_oi")
            fii_short = deriv_detail.get("fii_short_oi")
            fii_net = deriv_detail.get("fii_net_oi")
            fii_direction = deriv_detail.get("market_direction", "—")

            fi_c1, fi_c2, fi_c3, fi_c4 = st.columns(4)
            fi_c1.metric("PCR (proxy)", f"{pcr_val:.3f}" if pcr_val else "—")
            fi_c2.metric("PCR Signal", pcr_signal)
            fi_c3.metric("FII Net OI", f"{fii_net:+,.0f}" if fii_net is not None else "—")
            fi_c4.metric("FII Direction", fii_direction)

            if fii_long and fii_short:
                st.markdown(f"FII Long OI: `{fii_long:,.0f}` · FII Short OI: `{fii_short:,.0f}`")

    # ── Tab 3: Raw score detail ───────────────────────────────────────────────
    with p2a_tab3:
        st.markdown("#### Full Score Result (audit-ready)")
        st.json({k: v for k, v in result_2a.items() if k != "details"})
        st.markdown("**Technical detail:**")
        st.json(result_2a["details"].get("technicals", {}))
        st.markdown("**Derivatives detail:**")
        st.json(result_2a["details"].get("derivatives", {}))

else:
    st.info("Select a symbol and click **▶ Score** to run the Phase 2A scoring engine.")

st.markdown("---")
st.caption("⚠️ Paper / Internal mode. Not investment advice. Intraday trading carries a high risk of loss.")


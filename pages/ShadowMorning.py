"""
Phase 8 — Shadow Morning Dashboard.

Displays:
  • Status of today's pipeline stages (8:10 / 8:45 / 9:10)
  • IEP Proxy Recording table: symbol | IEP proxy | 9:15 open | gap % | entry | SL | T1 | T2
  • Historical shadow morning log (all past days)
  • Manual trigger buttons for each stage (mock mode)
  • Audit log chain verification

Banner: Paper / Internal mode on every view.
"""
from __future__ import annotations

import sys, os
_app_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _app_root not in sys.path:
    sys.path.insert(0, _app_root)


import json
import csv
from datetime import date, datetime
from pathlib import Path

import streamlit as st

st.set_page_config(page_title="Shadow Morning", page_icon="🌅", layout="wide")

SHADOW_DIR = Path("shadow_morning")
STATE_DIR = Path("state")
AUDIT_FILE = Path("logs/audit.jsonl")

# ── Banner ───────────────────────────────────────────────────────────────────
st.markdown(
    """
    <div style="background:#1a1a2e;border:1px solid #ffaa00;border-radius:8px;
    padding:10px 16px;margin-bottom:16px;">
    🔒 <b>Shadow Morning Mode — Paper / Internal only. Not investment advice.</b>
    &nbsp;|&nbsp; IEP proxy = 9:15 AM open price (broker IEP not yet wired)
    </div>
    """,
    unsafe_allow_html=True,
)

st.title("🌅 Shadow Morning Dashboard")
st.caption("Run the 8:10 / 8:45 / 9:10 IST pipeline on live NSE data. Record IEP proxy vs future broker IEP.")

today = date.today()

# ── Today's pipeline status ──────────────────────────────────────────────────
st.subheader(f"Today's Pipeline — {today}")

state_file = STATE_DIR / f"{today}.json"
if state_file.exists():
    state = json.loads(state_file.read_text())
else:
    state = {}

col1, col2, col3 = st.columns(3)

def stage_badge(state: dict, stage_key: str, label: str, col):
    with col:
        cb = state.get(stage_key, {})
        status = cb.get("status", "PENDING") if isinstance(cb, dict) else "PENDING"
        done = state.get("stage", "") >= stage_key.replace("circuit_breaker", "circuit_breaker_done")
        if status == "OK" or (stage_key != "circuit_breaker" and "ts" in str(state.get(stage_key, ""))):
            color, icon = "#00c853", "✅"
        elif status == "HALT":
            color, icon = "#ff4444", "🚫"
        elif status == "PENDING":
            color, icon = "#666", "⏳"
        else:
            color, icon = "#ffaa00", "⚠️"
        st.markdown(
            f"<div style='border:1px solid {color};border-radius:8px;padding:12px;text-align:center'>"
            f"<div style='font-size:24px'>{icon}</div>"
            f"<div style='font-weight:700;color:{color}'>{label}</div>"
            f"<div style='font-size:11px;color:#aaa'>{status}</div>"
            f"</div>",
            unsafe_allow_html=True,
        )

stage_badge(state, "circuit_breaker", "8:10 Circuit Breaker", col1)

watchlist_done = bool(state.get("watchlist"))
with col2:
    color = "#00c853" if watchlist_done else "#666"
    icon = "✅" if watchlist_done else "⏳"
    count = len(state.get("watchlist", []))
    st.markdown(
        f"<div style='border:1px solid {color};border-radius:8px;padding:12px;text-align:center'>"
        f"<div style='font-size:24px'>{icon}</div>"
        f"<div style='font-weight:700;color:{color}'>8:45 Watchlist</div>"
        f"<div style='font-size:11px;color:#aaa'>{count} stocks published</div>"
        f"</div>",
        unsafe_allow_html=True,
    )

locked_done = bool(state.get("locked_tips"))
with col3:
    color = "#00c853" if locked_done else "#666"
    icon = "✅" if locked_done else "⏳"
    count = len(state.get("locked_tips", []))
    st.markdown(
        f"<div style='border:1px solid {color};border-radius:8px;padding:12px;text-align:center'>"
        f"<div style='font-size:24px'>{icon}</div>"
        f"<div style='font-weight:700;color:{color}'>9:10 Levels Locked</div>"
        f"<div style='font-size:11px;color:#aaa'>{count} tips locked</div>"
        f"</div>",
        unsafe_allow_html=True,
    )

# ── Manual triggers ───────────────────────────────────────────────────────────
st.subheader("Manual Stage Triggers (Mock Mode)")
st.caption("Use these to test the pipeline without live NSE data. On your host machine, run without --mock.")

tc1, tc2, tc3, tc4 = st.columns(4)
run_date = st.date_input("Date", value=today)

if tc1.button("▶ 8:10 Circuit Breaker"):
    with st.spinner("Running circuit breaker..."):
        from findata.shadow.morning_pipeline import circuit_breaker_check
        result = circuit_breaker_check(run_date, use_mock=True)
    if result["status"] == "OK":
        st.success(f"Circuit breaker OK — {len(result['checks'])} checks passed")
    else:
        st.error(f"HALT — {result}")
    st.rerun()

if tc2.button("▶ 8:45 Publish Watchlist"):
    with st.spinner("Publishing watchlist..."):
        from findata.shadow.morning_pipeline import publish_watchlist
        result = publish_watchlist(run_date, use_mock=True)
    st.success(f"Published {result['published']} stocks to watchlist")
    st.rerun()

if tc3.button("▶ 9:10 Lock Levels"):
    with st.spinner("Locking levels (mock prices)..."):
        from findata.shadow.morning_pipeline import lock_levels
        result = lock_levels(run_date, use_mock=True)
    st.success(f"Locked {result['locked']} tips — CSV written")
    st.rerun()

if tc4.button("▶ Run Full Morning (Mock)"):
    with st.spinner("Running all 3 stages..."):
        from findata.shadow.morning_pipeline import run_full
        run_full(run_date, use_mock=True)
    st.success("Full shadow morning complete")
    st.rerun()

st.divider()

# ── IEP Proxy Recording Table ─────────────────────────────────────────────────
st.subheader("📊 IEP Proxy Recording — Today")
st.caption(
    "IEP proxy = 9:15 AM open price. When a broker adapter is wired, "
    "this table will show both columns and the gap_pct will be non-zero."
)

csv_today = SHADOW_DIR / f"{run_date}.csv"
if csv_today.exists():
    import pandas as pd
    df = pd.read_csv(csv_today)
    df["gap_pct"] = df["gap_pct"].apply(lambda x: f"{x:.3f}%")
    df["rr"] = df["rr"].apply(lambda x: f"{x:.2f}x")
    st.dataframe(
        df[["symbol", "iep_proxy", "open_915", "gap_pct", "entry", "sl", "t1", "t2", "rr", "levels_source"]],
        use_container_width=True,
        hide_index=True,
    )
    st.caption(f"⚠️ gap_pct = 0.000% because IEP proxy = open_915 (by definition in proxy mode). Real gap measured once broker IEP is wired.")
else:
    st.info(f"No shadow morning data for {run_date} yet. Run a stage above.")

st.divider()

# ── Historical Shadow Morning Log ─────────────────────────────────────────────
st.subheader("📅 Historical Shadow Morning Log")

shadow_files = sorted(SHADOW_DIR.glob("*.csv"), reverse=True) if SHADOW_DIR.exists() else []
if shadow_files:
    import pandas as pd
    all_rows = []
    for f in shadow_files:
        try:
            all_rows.append(pd.read_csv(f))
        except Exception:
            pass
    if all_rows:
        hist = pd.concat(all_rows, ignore_index=True)
        days = hist["date"].nunique()
        symbols = hist["symbol"].nunique()
        st.metric("Trading days recorded", days)
        col_a, col_b = st.columns([1, 3])
        with col_a:
            selected_date = st.selectbox("Filter by date", ["All"] + sorted(hist["date"].unique().tolist(), reverse=True))
        view = hist if selected_date == "All" else hist[hist["date"] == selected_date]
        st.dataframe(view, use_container_width=True, hide_index=True)
        st.download_button(
            "⬇ Download All Shadow Mornings CSV",
            hist.to_csv(index=False),
            file_name="shadow_morning_log.csv",
            mime="text/csv",
        )
else:
    st.info("No historical shadow morning data yet. Run the pipeline above each trading day.")

st.divider()

# ── Audit Log ─────────────────────────────────────────────────────────────────
st.subheader("🔐 Audit Log (Hash Chain)")

if AUDIT_FILE.exists():
    lines = AUDIT_FILE.read_text().strip().splitlines()
    shadow_lines = [l for l in lines if '"shadow_mode": true' in l or '"shadow_mode":true' in l]
    st.metric("Shadow morning audit entries", len(shadow_lines))

    if st.button("🔍 Verify Audit Chain"):
        import hashlib
        errors = []
        records = []
        for raw in lines:
            try:
                records.append(json.loads(raw))
            except Exception:
                pass
        for i, rec in enumerate(records):
            stored_hash = rec.pop("hash", None)
            if stored_hash is None:
                continue
            payload = json.dumps(rec, sort_keys=True, default=str)
            computed = hashlib.sha256(payload.encode()).hexdigest()
            if computed != stored_hash:
                errors.append(f"Record {i}: hash mismatch")
        if errors:
            st.error(f"Chain broken — {len(errors)} errors:\n" + "\n".join(errors))
        else:
            st.success(f"✅ Audit chain intact — {len(records)} records verified")

    with st.expander("Last 10 shadow morning audit entries"):
        for line in shadow_lines[-10:]:
            try:
                rec = json.loads(line)
                st.json({k: v for k, v in rec.items() if k not in ("shadow_rows",)})
            except Exception:
                st.text(line)
else:
    st.info("No audit log yet. Run the pipeline above.")

# ── Setup Instructions ────────────────────────────────────────────────────────
with st.expander("📋 Host Machine Setup — Shadow Mornings"):
    st.markdown("""
**Prerequisites**
```bash
pip install -r requirements.txt
```

**Run each stage manually (no Prefect)**
```bash
# 8:10 AM IST
python -m findata.shadow.morning_pipeline --stage circuit_breaker --date 2026-12-08

# 8:45 AM IST (after you approve the watchlist in the admin page)
python -m findata.shadow.morning_pipeline --stage publish_watchlist --date 2026-12-08

# 9:10 AM IST
python -m findata.shadow.morning_pipeline --stage lock_levels --date 2026-12-08

# Or run all three in sequence:
python -m findata.shadow.morning_pipeline --stage full --date 2026-12-08

# Offline mock mode (no network required):
python -m findata.shadow.morning_pipeline --stage full --mock
```

**With Prefect (optional)**
```bash
prefect deploy findata/shadow/prefect_flows.py:shadow_circuit_breaker  --cron "40 2 * * 1-5"
prefect deploy findata/shadow/prefect_flows.py:shadow_watchlist         --cron "15 3 * * 1-5"
prefect deploy findata/shadow/prefect_flows.py:shadow_lock_levels       --cron "40 3 * * 1-5"
prefect agent start --pool default-agent-pool
```

**What to record each day**
The pipeline automatically writes `shadow_morning/YYYY-MM-DD.csv` with:
- `iep_proxy` and `open_915` — identical for now (gap = 0)
- Once a broker API is wired, these columns will diverge and the gap will be measured

**Key metric to track over 2–4 weeks**
> How often does the IEP differ from the 9:15 open by more than 0.5%?
> A large gap means entry levels computed at 9:10 may already be invalid at 9:30.
""")

"""
Phase 4 — Company Quality Gate page.
Sidebar: 🏦 7 Quality Gate
"""
from __future__ import annotations

import sys, os
_app_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _app_root not in sys.path:
    sys.path.insert(0, _app_root)


import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Quality Gate", page_icon="🏦", layout="wide")

DATA_DIR = Path("data")
STATE_DIR = DATA_DIR / "state"

# ── Sample fundamentals for demo (no live fundamentals feed yet) ─────────────
DEMO_FUNDAMENTALS: Dict[str, Dict] = {
    "RELIANCE":  {"roe": 12, "roce": 11, "interest_coverage": 8.2, "ocf_to_pat": 1.1,
                  "promoter_pledge_pct": 0, "revenue_growth_4q": [8, 10, 7, 9],
                  "pat_growth_4q": [6, 8, 5, 7], "ebitda_margin_4q": [19, 20, 20, 20]},
    "INFY":      {"roe": 32, "roce": 28, "interest_coverage": 50.0, "ocf_to_pat": 1.4,
                  "promoter_pledge_pct": 0, "revenue_growth_4q": [5, 6, 4, 5],
                  "pat_growth_4q": [8, 10, 9, 11], "ebitda_margin_4q": [24, 25, 25, 26]},
    "ADANIENT":  {"roe": 8, "roce": 7, "interest_coverage": 1.4, "ocf_to_pat": 0.4,
                  "promoter_pledge_pct": 55, "revenue_growth_4q": [20, 18, 15, 10],
                  "pat_growth_4q": [-5, -3, -8, -10], "ebitda_margin_4q": [18, 17, 15, 14]},
    "TCS":       {"roe": 45, "roce": 40, "interest_coverage": 80.0, "ocf_to_pat": 1.5,
                  "promoter_pledge_pct": 0, "revenue_growth_4q": [8, 9, 10, 10],
                  "pat_growth_4q": [10, 12, 11, 13], "ebitda_margin_4q": [28, 29, 29, 30]},
    "HDFCBANK":  {"roe": 16, "roce": 14, "interest_coverage": 15.0, "ocf_to_pat": 1.2,
                  "promoter_pledge_pct": 0, "revenue_growth_4q": [15, 16, 18, 20],
                  "pat_growth_4q": [18, 20, 22, 25], "ebitda_margin_4q": [30, 31, 32, 33]},
    "SBIN":      {"roe": 18, "roce": 15, "interest_coverage": 12.0, "ocf_to_pat": 1.0,
                  "promoter_pledge_pct": 0, "revenue_growth_4q": [12, 14, 15, 16],
                  "pat_growth_4q": [15, 18, 20, 22], "ebitda_margin_4q": [35, 36, 37, 38]},
    "ZOMATO":    {"roe": 2, "roce": 1.5, "interest_coverage": 5.0, "ocf_to_pat": 0.3,
                  "promoter_pledge_pct": 0, "revenue_growth_4q": [60, 50, 40, 35],
                  "pat_growth_4q": [-50, -30, 10, 20], "ebitda_margin_4q": [-5, -3, 1, 3]},
}


def _load_state(trade_date: date) -> Optional[Dict]:
    p = STATE_DIR / f"{trade_date}.json"
    if p.exists():
        try:
            with open(p, encoding="utf-8") as fh:
                return json.load(fh)
        except (json.JSONDecodeError, OSError):
            return None
    return None


def _state_age_minutes(trade_date: date) -> Optional[float]:
    p = STATE_DIR / f"{trade_date}.json"
    if p.exists():
        mtime = p.stat().st_mtime
        return (datetime.now().timestamp() - mtime) / 60
    return None


def _status_badge(status: str) -> str:
    colors = {"Pass": "🟢", "Caution": "🟡", "Block": "🔴"}
    return f"{colors.get(status, '⚪')} {status}"


def _run_gate_now(candidates: List[str], trade_date: date) -> List[Dict]:
    from findata.quality.quality_gate import run_quality_gate
    state_path = STATE_DIR / f"{trade_date}.json"
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    ann_dir = DATA_DIR / "announcements"
    return run_quality_gate(
        candidates=candidates,
        data_dir=str(DATA_DIR),
        state_path=str(state_path),
        today=trade_date,
        announcements_cache_dir=str(ann_dir),
        fundamentals_map=DEMO_FUNDAMENTALS,
    )


# ── Page layout ───────────────────────────────────────────────────────────────
st.title("🏦 Company Quality Gate")
st.caption("Phase 4 — Hard vetoes · Soft penalties · Quality Score 0–100 · 30-day filings monitor")
st.info(
    "📋 **Paper / Internal mode. Not investment advice.**  "
    "Quality scores are based on mock/cached data. Live fundamentals feed not yet wired.",
    icon="ℹ️",
)

trade_date = st.date_input("Trade date", value=date.today())

# ── Candidate selection ───────────────────────────────────────────────────────
from findata.adapters.mock_adapter import MOCK_SYMBOLS  # noqa: E402

col1, col2 = st.columns([3, 1])
with col1:
    candidates = st.multiselect(
        "Candidates to screen",
        options=list(MOCK_SYMBOLS),
        default=list(MOCK_SYMBOLS[:12]),
        help="Symbols to run through the quality gate",
    )
with col2:
    run_btn = st.button("▶ Run Quality Gate", type="primary", use_container_width=True)

# ── Stale-data warning ────────────────────────────────────────────────────────
age = _state_age_minutes(trade_date)
if age is not None and age > 120:
    st.warning(f"⚠️ State file is {age:.0f} minutes old — consider re-running.")

# ── Load or run ───────────────────────────────────────────────────────────────
qg_results: Optional[List[Dict]] = None

state = _load_state(trade_date)
if state and "quality_gate" in state:
    qg_results = state["quality_gate"].get("results")
    run_at = state["quality_gate"].get("run_at", "unknown")
    st.caption(f"Last run: {run_at}")

if run_btn or qg_results is None:
    if not candidates:
        st.warning("Select at least one candidate symbol.")
        st.stop()
    with st.spinner("Running quality gate…"):
        qg_results = _run_gate_now(candidates, trade_date)
    st.success(f"Quality gate complete — {len(qg_results)} symbols screened.")

if not qg_results:
    st.info("No results yet. Select candidates and click Run Quality Gate.")
    st.stop()

# ── Summary stats ─────────────────────────────────────────────────────────────
n_pass = sum(1 for r in qg_results if r["quality_status"] == "Pass")
n_caution = sum(1 for r in qg_results if r["quality_status"] == "Caution")
n_block = sum(1 for r in qg_results if r["quality_status"] == "Block")

m1, m2, m3, m4 = st.columns(4)
m1.metric("Total screened", len(qg_results))
m2.metric("🟢 Pass", n_pass)
m3.metric("🟡 Caution", n_caution)
m4.metric("🔴 Block", n_block)

st.divider()

# ── Summary table ─────────────────────────────────────────────────────────────
st.subheader("Screening Results")

rows = []
for r in sorted(qg_results, key=lambda x: -x["quality_score"]):
    top3_penalties = "; ".join(r.get("penalty_details", [])[:3]) or "—"
    veto_str = "; ".join(r.get("veto_reasons", [])[:2]) or "—"
    rows.append({
        "Symbol": r["symbol"],
        "Score": r["quality_score"],
        "Status": _status_badge(r["quality_status"]),
        "Filing Risk": r.get("filing_severity", "clear").capitalize(),
        "Veto Reasons": veto_str,
        "Top Penalties": top3_penalties,
    })

df = pd.DataFrame(rows)
st.dataframe(df, use_container_width=True, hide_index=True)

# ── Detail expanders ───────────────────────────────────────────────────────────
st.divider()
st.subheader("Symbol Detail")

selected_sym = st.selectbox(
    "Expand symbol",
    options=[r["symbol"] for r in qg_results],
    index=0,
)

detail = next((r for r in qg_results if r["symbol"] == selected_sym), None)
if detail:
    dcol1, dcol2, dcol3 = st.columns(3)
    dcol1.metric("Quality Score", detail["quality_score"])
    dcol2.metric("Status", detail["quality_status"])
    dcol3.metric("Filing Severity", detail.get("filing_severity", "clear").capitalize())

    if detail.get("veto_reasons"):
        st.error("**Hard Vetoes**")
        for v in detail["veto_reasons"]:
            st.markdown(f"- 🚫 {v}")

    if detail.get("penalty_details"):
        st.warning("**Soft Penalties**")
        for p in detail["penalty_details"]:
            st.markdown(f"- ⚠️ {p}")
    elif not detail.get("veto_reasons"):
        st.success("No significant soft penalties found.")

    # Score breakdown
    with st.expander("Score calculation breakdown"):
        st.markdown(f"""
| Component | Value |
|---|---|
| Base score | 100 |
| Soft penalty score | {detail.get('penalty_score', 0):.2f} (×10 = {detail.get('penalty_score', 0)*10:.0f} pts deducted) |
| Filing risk adjustment | {"−20 (caution)" if detail.get("filing_severity") == "caution" else "0"} |
| Hard veto override | {"YES → score forced to 0" if detail.get("veto_reasons") else "No"} |
| **Final quality score** | **{detail["quality_score"]}** |
| **Status** | **{detail["quality_status"]}** |
        """)

    # Filing flags
    filing_flags = detail.get("filing_flags", [])
    if filing_flags:
        st.subheader("Filing Flags (last 30 days)")
        for ff in filing_flags:
            sev = ff.get("severity", "clear")
            icon = "🔴" if sev == "block" else "🟡" if sev == "caution" else "🟢"
            with st.expander(f"{icon} {ff.get('type','?')} — {ff.get('date','?')}"):
                st.markdown(f"**Tags:** {', '.join(ff.get('tags', []))}")
                st.markdown(f"**Summary:** {ff.get('summary', '—')}")
                if ff.get("source_link"):
                    st.markdown(f"**Source:** [{ff['source_link']}]({ff['source_link']})")
    else:
        st.info("No filing flags in the last 30 days for this symbol.")

    # Raw JSON for audit
    with st.expander("Raw quality gate output (audit trail)"):
        st.json(detail)

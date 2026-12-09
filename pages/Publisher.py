"""
Phase 5 — Two-Stage Publisher & Risk Engine Demo

Streamlit page simulating the full 8:10 AM → 8:45 AM → 9:09 AM pipeline.
"""

import json
import sys
import os
from datetime import date, datetime
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).parent.parent))

from findata.storage import FileStore
from findata.risk.engine import RiskEngine
from findata.publisher.stage1 import Stage1Publisher
from findata.publisher.stage2 import Stage2Publisher

st.set_page_config(page_title="Phase 5 — Publisher", page_icon="🚀", layout="wide")

st.title("🚀 Phase 5: Risk Engine & Two-Stage Publisher")
st.caption("Simulates the full 8:10 AM → Stage 1 (8:45 AM) → Stage 2 (9:09 AM) pipeline")

# ── Banner ────────────────────────────────────────────────────────────────
st.info("📋 **Paper / Internal mode — Not investment advice.** Intraday trading carries a high risk of loss.")

# ── Storage setup ─────────────────────────────────────────────────────────
DATA_DIR = Path("data")
STATE_DIR = Path("state")
AUDIT_LOG = Path("logs/audit.jsonl")

store = FileStore(str(DATA_DIR), str(STATE_DIR), str(AUDIT_LOG))
risk_engine = RiskEngine(store)
stage1 = Stage1Publisher(store)
stage2 = Stage2Publisher(store)

trade_date = date.today()

st.markdown(f"**Trading date:** `{trade_date.isoformat()}`")

# ── Tabs ──────────────────────────────────────────────────────────────────
tab_risk, tab_stage1, tab_stage2, tab_admin, tab_audit = st.tabs([
    "📊 Risk Engine", "✅ Stage 1 Approval", "🔒 Stage 2 Auto-Publish",
    "🛡️ Admin Interface", "🔗 Audit Log"
])

# ══════════════════════════════════════════════════════════════════════════
# TAB 1: Risk Engine
# ══════════════════════════════════════════════════════════════════════════
with tab_risk:
    st.subheader("Risk Engine — Scoring Aggregator & Tip Generator")

    with st.expander("⚙️ Regime Configuration", expanded=False):
        c1, c2, c3 = st.columns(3)
        fii_net = c1.slider("FII Net (₹ Cr)", -5000, 5000, 1200)
        us_signal = c2.slider("US Signal", -1.0, 1.0, 0.4, 0.1)
        gift_nifty = c3.slider("Gift Nifty Signal", -1.0, 1.0, 0.3, 0.1)

    regime = risk_engine.regime_filter(fii_net, us_signal, gift_nifty)

    rcol1, rcol2, rcol3, rcol4 = st.columns(4)
    rcol1.metric("Regime Bias", regime["bias"])
    rcol2.metric("Tip Multiplier", f"{regime['tip_multiplier']:.0%}")
    rcol3.metric("No Trade Today", "🔴 YES" if regime["no_trade_today"] else "🟢 No")
    rcol4.metric("FII Net", f"₹{fii_net:+,.0f} Cr")

    st.markdown("---")
    st.subheader("Generate Sample Candidates")

    # Mock scored stocks
    MOCK_STOCKS = [
        {"symbol": "RELIANCE",   "news_score": 0.3,  "global_score": 0.4, "derivatives_score": 0.5, "technical_score": 0.6, "quality_status": "Pass",    "quality_score": 82, "next_event": "Q3 results Jan 15", "overnight_move_pct": 0.8, "atr_pct": 1.1},
        {"symbol": "TCS",        "news_score": 0.5,  "global_score": 0.6, "derivatives_score": 0.3, "technical_score": 0.4, "quality_status": "Pass",    "quality_score": 91, "next_event": "Q3 results Jan 9",  "overnight_move_pct": 0.3, "atr_pct": 0.9},
        {"symbol": "HDFCBANK",   "news_score": 0.2,  "global_score": 0.3, "derivatives_score": 0.4, "technical_score": 0.5, "quality_status": "Pass",    "quality_score": 78, "next_event": "None scheduled",   "overnight_move_pct": 1.2, "atr_pct": 1.3},
        {"symbol": "INFY",       "news_score": 0.6,  "global_score": 0.7, "derivatives_score": 0.2, "technical_score": 0.5, "quality_status": "Caution", "quality_score": 62, "next_event": "Q3 results Jan 16","overnight_move_pct": 0.5, "atr_pct": 1.0},
        {"symbol": "ZEEL",       "news_score": -0.6, "global_score": 0.1, "derivatives_score":-0.4, "technical_score":-0.5, "quality_status": "Caution", "quality_score": 45, "next_event": "Board meeting Jan 10","overnight_move_pct": 0.2, "atr_pct": 2.1},
        {"symbol": "ADANIENT",   "news_score": -0.3, "global_score": 0.2, "derivatives_score": 0.1, "technical_score": 0.0, "quality_status": "Block",   "quality_score": 30, "next_event": "None scheduled",   "overnight_move_pct": 2.1, "atr_pct": 3.5},
        {"symbol": "SUNPHARMA",  "news_score": 0.4,  "global_score": 0.3, "derivatives_score": 0.3, "technical_score": 0.4, "quality_status": "Pass",    "quality_score": 75, "next_event": "None scheduled",   "overnight_move_pct": 0.6, "atr_pct": 1.2},
        {"symbol": "WIPRO",      "news_score": 0.1,  "global_score": 0.5, "derivatives_score": 0.2, "technical_score": 0.3, "quality_status": "Pass",    "quality_score": 72, "next_event": "Q3 results Jan 17","overnight_move_pct": 0.9, "atr_pct": 1.1},
        {"symbol": "TATASTEEL",  "news_score": 0.2,  "global_score": 0.4, "derivatives_score": 0.5, "technical_score": 0.3, "quality_status": "Pass",    "quality_score": 68, "next_event": "None scheduled",   "overnight_move_pct": 1.5, "atr_pct": 1.8},
    ]

    if st.button("🎯 Generate Tips (Risk Engine)", type="primary"):
        tips = risk_engine.generate_tips(trade_date, MOCK_STOCKS, regime)

        bullish = [t for t in tips if not t.avoid]
        avoid = [t for t in tips if t.avoid]

        st.success(f"Generated **{len(bullish)}** tip(s) + **{len(avoid)}** Avoid entry(s)")

        if bullish:
            st.markdown("**📈 Today's Tip Candidates:**")
            rows = []
            for t in bullish:
                rows.append({
                    "Symbol": t.symbol, "Bias": t.bias, "Confidence": t.confidence,
                    "Quality": t.quality_status, "Score": f"{t.composite_score:+.3f}",
                    "Modules ✓": t.modules_agreeing, "Reason": t.reason[:60],
                })
            st.dataframe(rows, use_container_width=True)

        if avoid:
            st.markdown("**⚠️ Avoid Today:**")
            avoid_rows = [{"Symbol": t.symbol, "Score": f"{t.composite_score:+.3f}", "Reason": t.reason[:60]} for t in avoid]
            st.dataframe(avoid_rows, use_container_width=True)

        # Save candidates to state
        all_dicts = [t.to_dict() for t in bullish]
        stage1.set_candidates(trade_date, all_dicts)
        st.info(f"✅ Candidates saved to `state/{trade_date}.json` — ready for Stage 1 approval.")

# ══════════════════════════════════════════════════════════════════════════
# TAB 2: Stage 1 Approval
# ══════════════════════════════════════════════════════════════════════════
with tab_stage1:
    st.subheader("Stage 1 — Manual Analyst Approval (~8:30–8:45 AM)")
    st.caption("Fail-closed: nothing publishes if no stock is approved.")

    s1_status = stage1.get_status(trade_date)
    state = store.read_state(trade_date)

    scol1, scol2, scol3 = st.columns(3)
    scol1.metric("Status", s1_status["status"].replace("_", " ").title())
    scol2.metric("Candidates", len(s1_status["candidates"]))
    scol3.metric("Approved", sum(1 for c in s1_status["candidates"] if c.get("decision") == "approved"))

    if not s1_status["candidates"]:
        st.warning("No candidates yet. Run the Risk Engine tab first.")
    else:
        st.markdown("**Approve or reject each candidate:**")
        analyst_id = st.text_input("Analyst ID", value="analyst_1", key="s1_analyst")

        for c in s1_status["candidates"]:
            sym = c["symbol"]
            decision = c.get("decision", "pending")
            with st.container():
                col_sym, col_info, col_actions = st.columns([1.5, 4, 2])
                with col_sym:
                    st.markdown(f"**{sym}**")
                    qual = c.get("quality_status", "?")
                    score = c.get("quality_score", 0)
                    if qual == "Pass":
                        st.markdown(f":green[Pass {score}]")
                    elif qual == "Caution":
                        st.markdown(f":orange[Caution {score}]")
                    else:
                        st.markdown(f":red[Block {score}]")
                with col_info:
                    st.caption(c.get("reason", "")[:80])
                    st.caption(f"Confidence: {c.get('confidence','?')} | Score: {c.get('composite_score',0):+.3f}")
                with col_actions:
                    if decision == "approved":
                        st.success("✅ Approved")
                    elif decision == "rejected":
                        st.error("❌ Rejected")
                    else:
                        a_col, r_col = st.columns(2)
                        if a_col.button("✅", key=f"approve_{sym}", help="Approve"):
                            stage1.approve_stock(trade_date, sym, analyst_id)
                            st.rerun()
                        if r_col.button("❌", key=f"reject_{sym}", help="Reject"):
                            stage1.reject_stock(trade_date, sym, analyst_id, "analyst_rejected")
                            st.rerun()
                st.divider()

        approved_count = sum(1 for c in s1_status["candidates"] if c.get("decision") == "approved")
        if s1_status["status"] != "published":
            if st.button("🚀 Publish Watchlist (Stage 1)", type="primary", disabled=(approved_count == 0)):
                result = stage1.publish_watchlist(trade_date, analyst_id)
                if result["published"]:
                    st.success(f"✅ Stage 1 watchlist published — {result['count']} stock(s)")
                else:
                    st.error("❌ Fail-closed: no stocks approved.")
                st.rerun()
        else:
            st.success(f"✅ Stage 1 watchlist published at {s1_status.get('published_at','')[:19]}")

# ══════════════════════════════════════════════════════════════════════════
# TAB 3: Stage 2 Auto-Publish
# ══════════════════════════════════════════════════════════════════════════
with tab_stage2:
    st.subheader("Stage 2 — Auto-Publish Locked Levels (~9:09–9:11 AM)")
    st.caption("Deterministic rules only. Analyst can only Emergency Cancel, not add stocks.")

    s1_status_2 = stage1.get_status(trade_date)
    state2 = store.read_state(trade_date)

    if s1_status_2["status"] != "published":
        st.warning("Stage 1 watchlist not published yet. Complete Stage 1 first.")
    else:
        st.markdown("**Inject mock IEP prices (simulates the final pre-open equilibrium):**")
        watchlist = s1_status_2["watchlist"]
        iep_data = {}
        for w in watchlist:
            sym = w["symbol"]
            prev_close = w.get("prev_close", 1000.0) or 1000.0
            iep_val = st.number_input(
                f"IEP for {sym}", value=round(float(prev_close) * 1.004, 2),
                key=f"iep_{sym}", step=0.5
            )
            iep_data[sym] = iep_val

        # Inject ATR and pivot into watchlist items for level computation
        for w in watchlist:
            iep = iep_data.get(w["symbol"], 1000.0)
            if not w.get("atr"):
                w["atr"] = iep * 0.012
            if not w.get("pivot"):
                w["pivot"] = iep * 0.998
            if not w.get("r1"):
                w["r1"] = iep * 1.005
            if not w.get("r2"):
                w["r2"] = iep * 1.012
            if not w.get("s1"):
                w["s1"] = iep * 0.995
            if not w.get("prev_close"):
                w["prev_close"] = iep * 0.998
            w["planned_reward_pts"] = iep * 0.015

        store.update_state(trade_date, {"watchlist": watchlist})

        if st.button("⚡ Run Stage 2 Auto-Publish", type="primary"):
            result = stage2.run_auto_publish(trade_date, iep_data)
            confirmed = result.get("confirmed", [])
            cancelled = result.get("cancelled", [])

            st.success(f"✅ Stage 2 complete — {len(confirmed)} confirmed, {len(cancelled)} cancelled")

            if confirmed:
                st.markdown("**🔒 Locked Tips:**")
                rows = []
                for r in confirmed:
                    lvl = r.get("levels", {})
                    rows.append({
                        "Symbol": r["symbol"],
                        "Entry ₹": f"₹{lvl.get('entry', 0):.2f}",
                        "Stop Loss ₹": f"₹{lvl.get('stop_loss', 0):.2f}",
                        "Target 1 ₹": f"₹{lvl.get('target1', 0):.2f}",
                        "Target 2 ₹": f"₹{lvl.get('target2', 0):.2f}",
                        "R:R": f"{lvl.get('rr_ratio', 0):.1f}x",
                        "Risk pts": f"{lvl.get('risk_pts', 0):.2f}",
                    })
                st.dataframe(rows, use_container_width=True)

            if cancelled:
                st.markdown("**❌ Cancelled:**")
                for c in cancelled:
                    st.warning(f"{c.get('symbol','?')} — {c.get('reason','?')}")

            st.rerun()
        else:
            locked = state2.get("locked_tips", [])
            if locked:
                st.markdown("**Current locked tips:**")
                rows = []
                for tip in locked:
                    rows.append({
                        "Symbol": tip.get("symbol"),
                        "Status": tip.get("status"),
                        "Entry": f"₹{tip['entry']:.2f}" if tip.get("entry") else "—",
                        "SL": f"₹{tip['stop_loss']:.2f}" if tip.get("stop_loss") else "—",
                        "T1": f"₹{tip['target1']:.2f}" if tip.get("target1") else "—",
                        "R:R": f"{tip['rr_ratio']:.1f}x" if tip.get("rr_ratio") else "—",
                    })
                st.dataframe(rows, use_container_width=True)

        # Emergency cancel section
        st.markdown("---")
        st.subheader("🚨 Emergency Cancel")
        state_ec = store.read_state(trade_date)
        locked_ec = state_ec.get("locked_tips", [])
        active_tips = [t for t in locked_ec if t.get("status") == "Confirmed"]

        if active_tips:
            ec_sym = st.selectbox("Cancel specific tip:", [t["symbol"] for t in active_tips], key="ec_sym")
            ec_reason = st.text_input("Reason (required):", key="ec_reason")
            ec_analyst = st.text_input("Analyst ID:", value="analyst_1", key="ec_analyst")
            if st.button("🚨 Emergency Cancel Tip", type="secondary"):
                if ec_reason:
                    r = stage2.emergency_cancel_tip(trade_date, ec_sym, ec_analyst, ec_reason)
                    st.warning(f"⚠️ {ec_sym} cancelled and logged.")
                    st.rerun()
                else:
                    st.error("Reason is required for Emergency Cancel.")

        st.markdown("---")
        kill_reason = st.text_input("Day Kill Switch reason:", key="kill_reason")
        kill_analyst = st.text_input("Analyst ID:", value="analyst_1", key="kill_analyst")
        if st.button("🔴 DAY KILL SWITCH — Cancel ALL Remaining Tips", type="secondary"):
            if kill_reason:
                r = stage2.emergency_cancel_day(trade_date, kill_analyst, kill_reason)
                st.error(f"🔴 ALL tips cancelled by {kill_analyst}: {kill_reason}")
                st.rerun()
            else:
                st.error("Reason is required for the Day Kill Switch.")

# ══════════════════════════════════════════════════════════════════════════
# TAB 4: Admin Interface Info
# ══════════════════════════════════════════════════════════════════════════
with tab_admin:
    st.subheader("🛡️ Analyst Web Admin Interface")
    st.markdown("""
    The **FastAPI + HTMX admin interface** (`findata/admin/app.py`) runs as a separate service.

    **To run locally:**
    ```bash
    pip install fastapi uvicorn jinja2 python-multipart
    uvicorn findata.admin.app:app --host 0.0.0.0 --port 8001
    # Then open http://localhost:8001/admin/
    # Default credentials: analyst / changeme (set ADMIN_USER + ADMIN_PASS env vars)
    ```

    **Routes available:**
    | Route | Action |
    |---|---|
    | `GET /admin/` | Dashboard — candidates, watchlist, locked tips |
    | `POST /admin/approve/{symbol}` | Approve a candidate (HTMX partial) |
    | `POST /admin/reject/{symbol}` | Reject a candidate (HTMX partial) |
    | `POST /admin/publish` | Publish Stage 1 watchlist |
    | `POST /admin/cancel/{symbol}` | Emergency Cancel single tip |
    | `POST /admin/cancel_day` | Day-level kill switch |
    | `GET /admin/scorecard` | 30-day scorecard (read-only) |
    | `GET /admin/audit` | Audit log with chain verification |
    | `GET /admin/api/status` | JSON status for Telegram bot |

    **Security:** HTTP Basic Auth. Set `ADMIN_USER` and `ADMIN_PASS` environment variables before use.
    Replace with proper auth (OAuth2 / session tokens) before any broader team access.

    **Phone-friendly:** All pages use a responsive mobile-first layout with HTMX for instant partial updates.
    """)

# ══════════════════════════════════════════════════════════════════════════
# TAB 5: Audit Log
# ══════════════════════════════════════════════════════════════════════════
with tab_audit:
    st.subheader("🔗 Tamper-Evident Audit Log")

    verify = store.verify_audit_log()
    if verify["valid"]:
        st.success(f"✅ Hash chain intact — {verify['total_records']} records verified")
    else:
        st.error(f"❌ Hash chain broken at seq {verify['broken_at_seq']} — {len(verify['errors'])} error(s)")

    records = store.read_audit_log()[-30:][::-1]
    if not records:
        st.info("No audit records yet. Run the Risk Engine and Stage 1 tabs to generate events.")
    else:
        rows = []
        for r in records:
            rows.append({
                "Seq": r.get("seq"),
                "Timestamp": r.get("timestamp", "")[:19],
                "Event": r.get("event"),
                "Symbol(s)": ", ".join(r["symbols"]) if r.get("symbols") else r.get("symbol", ""),
                "Analyst": r.get("analyst_id", ""),
                "Hash": r.get("hash", "")[:12],
            })
        st.dataframe(rows, use_container_width=True)

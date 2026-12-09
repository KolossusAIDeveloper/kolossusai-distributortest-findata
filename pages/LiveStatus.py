"""
Phase 6 — Live Status Engine demo page.
Shows: live tip status state machine, feed guard, analyst alert queue,
push notification stubs, and audit trail.
"""

import sys, os
_app_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _app_root not in sys.path:
    sys.path.insert(0, _app_root)


import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import streamlit as st

from findata.live.status_engine import StatusEngine, TipStatus, TERMINAL_STATES
from findata.live.feed_guard import FeedGuard
from findata.live.notifications import NotificationService
from findata.live.analyst_alerts import AnalystAlertQueue, AlertType, AlertDecision
from findata.storage.file_store import FileStore

IST = ZoneInfo("Asia/Kolkata")

st.set_page_config(page_title="Live Status Engine — Phase 6", layout="wide")

st.title("📡 Phase 6 — Live Status Engine")
st.caption("9:15 AM – 3:30 PM IST · Locked levels are NEVER edited · Status layer only")
st.info(
    "**Paper / Internal mode. Not investment advice.** "
    "Intraday trading carries a high risk of loss.",
    icon="⚠️",
)

# ── Shared store / services ───────────────────────────────────────────────────
store    = FileStore()
notifier = NotificationService()
guard    = FeedGuard()
queue    = AnalystAlertQueue(store=store)

# ── Session state bootstrap ───────────────────────────────────────────────────
if "engine" not in st.session_state:
    engine = StatusEngine(store=store, notifier=notifier)
    # Seed three demo tips
    demo_tips = [
        ("RELIANCE",  2850.0, 2810.0, 2890.0, 2930.0),
        ("INFY",       1780.0, 1755.0, 1810.0, 1845.0),
        ("HDFCBANK",  1620.0, 1595.0, 1650.0, 1680.0),
    ]
    for sym, entry, sl, t1, t2 in demo_tips:
        engine.register_tip(sym, entry, sl, t1, t2)
    st.session_state["engine"] = engine
else:
    engine = st.session_state["engine"]

# ── Tabs ──────────────────────────────────────────────────────────────────────
tab_status, tab_feed, tab_alerts, tab_notifs, tab_audit = st.tabs([
    "📊 Tip Status", "🛡️ Feed Guard", "🔔 Analyst Alerts",
    "📲 Push Notifications", "📋 Audit Trail",
])

# ──────────────────────────────────────────────────────────────────────────────
# Tab 1 — Tip Status
# ──────────────────────────────────────────────────────────────────────────────
with tab_status:
    st.subheader("Live Tip Status Board")
    st.caption("Locked levels shown for reference — never editable. Status updates every minute in production.")

    STATUS_COLORS = {
        TipStatus.ACTIVE:              "🟡",
        TipStatus.TRIGGERED:           "🟢",
        TipStatus.CAUTION:             "🟠",
        TipStatus.EXIT_EARLY_ADVISORY: "🔵",
        TipStatus.TARGET1_HIT:         "🎯",
        TipStatus.TARGET2_HIT:         "🏆",
        TipStatus.SL_HIT:              "🔴",
        TipStatus.EXPIRED:             "⏰",
        TipStatus.SQUARED_OFF:         "✅",
        TipStatus.EMERGENCY_CANCELLED: "🚨",
        TipStatus.CANCELLED_PREOPEN:   "❌",
        TipStatus.CONFIRMED:           "🔒",
        TipStatus.WATCHLIST:           "👁️",
    }

    all_tips = engine.all_tips()
    for sym, ts in all_tips.items():
        icon  = STATUS_COLORS.get(ts.status, "●")
        terminal = ts.status in TERMINAL_STATES
        with st.expander(f"{icon} **{sym}** — {ts.status.value}", expanded=not terminal):
            col1, col2, col3, col4 = st.columns(4)
            col1.metric("Entry", f"₹{ts.entry:.2f}")
            col2.metric("SL", f"₹{ts.sl:.2f}" + (" (at entry)" if ts.sl_moved_to_entry else ""))
            col3.metric("Target 1", f"₹{ts.target1:.2f}")
            col4.metric("Target 2", f"₹{ts.target2:.2f}")

            if ts.transitions:
                st.markdown("**Status history:**")
                for tr in reversed(ts.transitions[-5:]):
                    st.markdown(
                        f"- `{tr['timestamp'][11:19]}` &nbsp; "
                        f"**{tr['from']}** → **{tr['to']}** &nbsp; _{tr['reason']}_"
                    )

            if not terminal:
                st.markdown("**Simulate price tick:**")
                sim_col1, sim_col2, sim_col3 = st.columns([2, 2, 1])
                price  = sim_col1.number_input(f"Price for {sym}", value=ts.entry, step=0.5, key=f"price_{sym}")
                volume = sim_col2.number_input(f"Volume", value=50000, step=1000, key=f"vol_{sym}")
                if sim_col3.button("▶ Tick", key=f"tick_{sym}"):
                    guard.record_tick()
                    if guard.is_feed_fresh():
                        engine.on_price_tick(
                            sym, price, float(volume),
                            datetime.now(IST),
                        )
                        st.rerun()
                    else:
                        st.warning(guard.banner_text())

                st.markdown("**Analyst actions:**")
                act_col1, act_col2, act_col3 = st.columns(3)
                with act_col1:
                    if st.button(f"⚠️ Mark Caution", key=f"caution_{sym}"):
                        try:
                            engine.mark_caution(sym, "Manual analyst flag", "demo_analyst")
                            st.rerun()
                        except ValueError as e:
                            st.error(str(e))
                with act_col2:
                    if st.button(f"🚪 Exit Advisory", key=f"exit_{sym}"):
                        try:
                            engine.issue_exit_advisory(sym, "Analyst-issued exit advisory", "demo_analyst")
                            st.rerun()
                        except ValueError as e:
                            st.error(str(e))
                with act_col3:
                    if st.button(f"🚨 Emergency Cancel", key=f"ecancel_{sym}"):
                        try:
                            engine.emergency_cancel(sym, "Demo emergency cancel", "demo_analyst")
                            st.rerun()
                        except ValueError as e:
                            st.error(str(e))

    st.divider()
    col_exp, col_sq = st.columns(2)
    with col_exp:
        if st.button("⏰ Check Expirations (simulate 11:00 AM)"):
            engine.check_expirations(datetime.now(IST).replace(hour=11, minute=0))
            st.rerun()
    with col_sq:
        if st.button("🔔 Force Square-Off (simulate 3:15 PM)"):
            engine.force_square_off(datetime.now(IST).replace(hour=15, minute=15))
            st.rerun()

# ──────────────────────────────────────────────────────────────────────────────
# Tab 2 — Feed Guard
# ──────────────────────────────────────────────────────────────────────────────
with tab_feed:
    st.subheader("Feed Guard — Stale Data Detection")
    status = guard.data_status()
    age    = guard.age_seconds()
    banner = guard.banner_text()

    color_map = {"fresh": "green", "delayed": "orange", "stale": "red"}
    st.markdown(f"### Status: :{color_map.get(status, 'gray')}[{status.upper()}]")

    if age is not None:
        st.metric("Feed age", f"{age:.1f} s")
    else:
        st.metric("Feed age", "No tick yet")

    if banner:
        st.warning(banner)
    else:
        st.success("✅ Feed is healthy — status changes enabled")

    col_a, col_b = st.columns(2)
    with col_a:
        if st.button("📡 Simulate fresh tick"):
            guard.record_tick()
            st.rerun()
    with col_b:
        st.markdown("""
        **Thresholds:**
        - Fresh: last tick ≤ 2 min ago
        - Delayed: last tick ≤ 5 min ago
        - Stale: > 5 min — status changes **paused**
        """)

# ──────────────────────────────────────────────────────────────────────────────
# Tab 3 — Analyst Alerts
# ──────────────────────────────────────────────────────────────────────────────
with tab_alerts:
    st.subheader("Analyst Alert Approval Queue")
    st.caption("Cancel and Exit alerts require analyst approval before being actioned.")

    pending = queue.pending()
    if pending:
        st.warning(f"🔔 {len(pending)} alert(s) awaiting approval")
        for alert in pending:
            with st.container(border=True):
                st.markdown(f"**{alert.symbol}** — `{alert.alert_type.value}` &nbsp; `{alert.raised_at[11:19]}`")
                st.markdown(f"_{alert.reason}_")
                a_col1, a_col2, a_col3 = st.columns([2, 1, 1])
                note = a_col1.text_input("Analyst note", key=f"note_{alert.alert_id}")
                with a_col2:
                    if st.button("✅ Approve", key=f"approve_{alert.alert_id}"):
                        queue.approve(alert.alert_id, "demo_analyst", note)
                        st.rerun()
                with a_col3:
                    if st.button("❌ Reject", key=f"reject_{alert.alert_id}"):
                        queue.reject(alert.alert_id, "demo_analyst", note)
                        st.rerun()
    else:
        st.success("No pending alerts.")

    st.divider()
    st.markdown("**Raise a test alert:**")
    r_col1, r_col2, r_col3 = st.columns(3)
    raise_sym  = r_col1.selectbox("Symbol", list(engine.all_tips().keys()), key="raise_sym")
    raise_type = r_col2.selectbox("Alert type", [a.value for a in AlertType], key="raise_type")
    raise_reason = r_col3.text_input("Reason", value="Test alert from UI", key="raise_reason")
    if st.button("🔔 Raise Alert"):
        queue.raise_alert(raise_sym, AlertType(raise_type), raise_reason)
        st.rerun()

    with st.expander("All alerts today"):
        for alert in queue.all_alerts():
            icon = {"Pending": "🕐", "Approved": "✅", "Rejected": "❌"}.get(alert.decision.value, "?")
            st.markdown(
                f"{icon} `{alert.alert_id}` &nbsp; **{alert.symbol}** "
                f"{alert.alert_type.value} → {alert.decision.value} "
                + (f"by `{alert.analyst_id}`" if alert.analyst_id else "")
            )

# ──────────────────────────────────────────────────────────────────────────────
# Tab 4 — Push Notifications
# ──────────────────────────────────────────────────────────────────────────────
with tab_notifs:
    st.subheader("Push Notification Stubs")
    firebase_set = bool(notifier._server_key)
    if firebase_set:
        st.success("✅ FIREBASE_SERVER_KEY is set — notifications go live via FCM")
    else:
        st.info(
            "FIREBASE_SERVER_KEY not set — notifications are logged locally (stub mode). "
            "Set the env var to send real FCM pushes."
        )

    st.markdown("**Manual send test:**")
    n_col1, n_col2, n_col3 = st.columns(3)
    n_sym   = n_col1.selectbox("Symbol", list(engine.all_tips().keys()), key="n_sym")
    n_event = n_col2.selectbox("Event", [
        "triggered", "sl_hit", "target_hit", "expired",
        "caution", "exit_advisory", "square_off", "emergency_cancel",
    ], key="n_event")
    n_price = n_col3.number_input("Price (optional)", value=0.0, step=0.5, key="n_price")
    if st.button("📲 Send test notification"):
        result = notifier.send(n_sym, n_event, price=n_price)
        if result:
            st.success(f"Notification sent (or logged in stub mode)")
        else:
            st.warning("Notification suppressed (quiet period or cap)")

    if notifier.sent_log:
        with st.expander(f"Sent log ({len(notifier.sent_log)} entries)"):
            for entry in reversed(notifier.sent_log[-20:]):
                st.json(entry)

# ──────────────────────────────────────────────────────────────────────────────
# Tab 5 — Audit Trail
# ──────────────────────────────────────────────────────────────────────────────
with tab_audit:
    st.subheader("Audit Trail — Hash-Chained JSONL")
    st.caption("Every status change, analyst action, and notification is appended to logs/audit.jsonl with its SHA-256 hash.")

    try:
        with open(store.audit_log_path) as f:
            lines = f.readlines()
        phase6_lines = [
            l for l in lines
            if any(k in l for k in ["tip_status_change", "analyst_alert"])
        ]
        st.metric("Phase 6 audit entries", len(phase6_lines))
        if phase6_lines:
            with st.expander("Latest 20 Phase 6 entries"):
                for line in reversed(phase6_lines[-20:]):
                    try:
                        st.json(json.loads(line))
                    except Exception:
                        st.code(line)
    except FileNotFoundError:
        st.info("No audit log yet — trigger a status change to create entries.")

    if st.button("🔍 Verify audit log chain integrity"):
        result = store.verify_audit_log()
        if result["valid"]:
            st.success(f"✅ Audit log is valid — {result['records_checked']} records checked")
        else:
            st.error(f"❌ Chain broken at record {result.get('failed_at')}: {result.get('error')}")

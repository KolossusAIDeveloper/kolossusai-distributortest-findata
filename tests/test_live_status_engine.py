"""Phase 6 — tests for live status engine, feed guard, notifications, analyst alerts."""

import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

from findata.live.status_engine import (
    StatusEngine, TipStatus, TERMINAL_STATES, StatusTransition,
)
from findata.live.feed_guard import FeedGuard
from findata.live.notifications import NotificationService
from findata.live.analyst_alerts import (
    AnalystAlertQueue, AlertType, AlertDecision,
)
from findata.storage.file_store import FileStore

IST = ZoneInfo("Asia/Kolkata")


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture()
def tmp_store(tmp_path):
    return FileStore(
        base_dir=str(tmp_path / "data"),
        state_dir=str(tmp_path / "state"),
        audit_log=str(tmp_path / "logs" / "audit.jsonl"),
    )


@pytest.fixture()
def engine(tmp_store):
    e = StatusEngine(store=tmp_store)
    e.register_tip("RELIANCE", entry=2850.0, sl=2810.0, target1=2890.0, target2=2930.0)
    e.register_tip("INFY",     entry=1780.0, sl=1755.0, target1=1810.0, target2=1845.0)
    return e


def ist_dt(h: int, m: int) -> datetime:
    return datetime.now(IST).replace(hour=h, minute=m, second=0, microsecond=0)


# ── State machine: initial state ──────────────────────────────────────────────

def test_register_tip_sets_active(engine):
    assert engine.get_status("RELIANCE") == TipStatus.ACTIVE
    assert engine.get_status("INFY")     == TipStatus.ACTIVE


def test_register_tip_levels_locked(engine):
    ts = engine.get_tip("RELIANCE")
    assert ts.entry   == 2850.0
    assert ts.sl      == 2810.0
    assert ts.target1 == 2890.0
    assert ts.target2 == 2930.0


# ── Trigger ───────────────────────────────────────────────────────────────────

def test_price_above_entry_triggers(engine):
    tick_time = ist_dt(9, 35)
    engine.on_price_tick("RELIANCE", 2851.0, 100_000, tick_time)
    assert engine.get_status("RELIANCE") == TipStatus.TRIGGERED


def test_price_below_entry_no_trigger(engine):
    tick_time = ist_dt(9, 35)
    engine.on_price_tick("RELIANCE", 2840.0, 100_000, tick_time)
    assert engine.get_status("RELIANCE") == TipStatus.ACTIVE


def test_trigger_before_930_not_allowed(engine):
    tick_time = ist_dt(9, 20)
    engine.on_price_tick("RELIANCE", 2900.0, 100_000, tick_time)
    assert engine.get_status("RELIANCE") == TipStatus.ACTIVE


def test_volume_below_threshold_no_trigger():
    engine = StatusEngine(volume_threshold=1.5)
    engine.register_tip("RELIANCE", 2850.0, 2810.0, 2890.0, 2930.0)
    # avg volume fn returns 100_000 → need >= 150_000 to trigger
    engine._volume_avg_fn = lambda s, m: 100_000
    engine.on_price_tick("RELIANCE", 2851.0, 80_000, ist_dt(9, 35))
    assert engine.get_status("RELIANCE") == TipStatus.ACTIVE


# ── SL Hit ────────────────────────────────────────────────────────────────────

def test_sl_hit_after_trigger(engine):
    engine.on_price_tick("RELIANCE", 2851.0, 100_000, ist_dt(9, 35))
    assert engine.get_status("RELIANCE") == TipStatus.TRIGGERED
    engine.on_price_tick("RELIANCE", 2805.0, 50_000, ist_dt(9, 40))
    assert engine.get_status("RELIANCE") == TipStatus.SL_HIT
    assert TipStatus.SL_HIT in TERMINAL_STATES


def test_no_further_transitions_after_sl_hit(engine):
    engine.on_price_tick("RELIANCE", 2851.0, 100_000, ist_dt(9, 35))
    engine.on_price_tick("RELIANCE", 2805.0, 50_000, ist_dt(9, 40))
    assert engine.get_status("RELIANCE") == TipStatus.SL_HIT
    # Additional tick should not change state
    engine.on_price_tick("RELIANCE", 2900.0, 100_000, ist_dt(9, 45))
    assert engine.get_status("RELIANCE") == TipStatus.SL_HIT


# ── Target Hit ────────────────────────────────────────────────────────────────

def test_target1_hit_moves_sl_to_entry(engine):
    engine.on_price_tick("RELIANCE", 2851.0, 100_000, ist_dt(9, 35))
    engine.on_price_tick("RELIANCE", 2892.0, 100_000, ist_dt(9, 45))
    assert engine.get_status("RELIANCE") == TipStatus.TARGET1_HIT
    ts = engine.get_tip("RELIANCE")
    assert ts.sl_moved_to_entry is True


def test_sl_at_entry_after_t1(engine):
    engine.on_price_tick("RELIANCE", 2851.0, 100_000, ist_dt(9, 35))
    engine.on_price_tick("RELIANCE", 2892.0, 100_000, ist_dt(9, 45))
    # Price drops below entry — should hit sl_at_entry
    engine.on_price_tick("RELIANCE", 2848.0, 100_000, ist_dt(9, 50))
    assert engine.get_status("RELIANCE") == TipStatus.SL_HIT


def test_target2_hit(engine):
    engine.on_price_tick("RELIANCE", 2851.0, 100_000, ist_dt(9, 35))
    engine.on_price_tick("RELIANCE", 2935.0, 100_000, ist_dt(9, 45))
    assert engine.get_status("RELIANCE") == TipStatus.TARGET2_HIT
    assert TipStatus.TARGET2_HIT in TERMINAL_STATES


# ── Same-candle ambiguity: SL wins ────────────────────────────────────────────

def test_same_candle_sl_wins_over_target1(engine):
    engine.on_price_tick("RELIANCE", 2851.0, 100_000, ist_dt(9, 35))
    # Price somehow shows both SL and T1 in same tick — SL wins
    engine.on_price_tick("RELIANCE", 2805.0, 100_000, ist_dt(9, 40))
    assert engine.get_status("RELIANCE") == TipStatus.SL_HIT


# ── Expiry ────────────────────────────────────────────────────────────────────

def test_active_tip_expires_at_1100(engine):
    engine.check_expirations(ist_dt(11, 0))
    assert engine.get_status("RELIANCE") == TipStatus.EXPIRED
    assert engine.get_status("INFY")     == TipStatus.EXPIRED


def test_triggered_tip_not_expired_at_1100(engine):
    engine.on_price_tick("RELIANCE", 2851.0, 100_000, ist_dt(9, 35))
    engine.check_expirations(ist_dt(11, 0))
    assert engine.get_status("RELIANCE") == TipStatus.TRIGGERED  # already past Active


def test_no_expiry_before_1100(engine):
    engine.check_expirations(ist_dt(10, 59))
    assert engine.get_status("RELIANCE") == TipStatus.ACTIVE


# ── Square-off ────────────────────────────────────────────────────────────────

def test_square_off_at_315(engine):
    engine.on_price_tick("RELIANCE", 2851.0, 100_000, ist_dt(9, 35))
    engine.force_square_off(ist_dt(15, 15))
    assert engine.get_status("RELIANCE") == TipStatus.SQUARED_OFF


def test_square_off_no_effect_before_315(engine):
    engine.on_price_tick("RELIANCE", 2851.0, 100_000, ist_dt(9, 35))
    engine.force_square_off(ist_dt(15, 10))
    assert engine.get_status("RELIANCE") == TipStatus.TRIGGERED


# ── Analyst: Caution → Exit Advisory ─────────────────────────────────────────

def test_caution_from_triggered(engine):
    engine.on_price_tick("RELIANCE", 2851.0, 100_000, ist_dt(9, 35))
    engine.mark_caution("RELIANCE", "RSI overbought", "analyst1")
    assert engine.get_status("RELIANCE") == TipStatus.CAUTION


def test_exit_advisory_from_caution(engine):
    engine.on_price_tick("RELIANCE", 2851.0, 100_000, ist_dt(9, 35))
    engine.mark_caution("RELIANCE", "Volume drying up", "analyst1")
    engine.issue_exit_advisory("RELIANCE", "Consider exit", "analyst1")
    assert engine.get_status("RELIANCE") == TipStatus.EXIT_EARLY_ADVISORY


def test_caution_invalid_from_active(engine):
    with pytest.raises(ValueError):
        engine.mark_caution("RELIANCE", "Bad state", "analyst1")


# ── Emergency Cancel ──────────────────────────────────────────────────────────

def test_emergency_cancel_from_active(engine):
    engine.emergency_cancel("RELIANCE", "Operator error", "analyst1")
    assert engine.get_status("RELIANCE") == TipStatus.EMERGENCY_CANCELLED


def test_emergency_cancel_from_triggered(engine):
    engine.on_price_tick("RELIANCE", 2851.0, 100_000, ist_dt(9, 35))
    engine.emergency_cancel("RELIANCE", "Breaking news", "analyst1")
    assert engine.get_status("RELIANCE") == TipStatus.EMERGENCY_CANCELLED


def test_emergency_cancel_terminal_raises(engine):
    engine.check_expirations(ist_dt(11, 0))
    with pytest.raises(ValueError):
        engine.emergency_cancel("RELIANCE", "Already expired", "analyst1")


# ── Audit log wiring ──────────────────────────────────────────────────────────

def test_status_transitions_logged(tmp_store):
    engine = StatusEngine(store=tmp_store)
    engine.register_tip("RELIANCE", 2850.0, 2810.0, 2890.0, 2930.0)
    engine.on_price_tick("RELIANCE", 2851.0, 100_000, ist_dt(9, 35))
    engine.on_price_tick("RELIANCE", 2805.0, 50_000, ist_dt(9, 40))

    with open(tmp_store.audit_log_path) as f:
        entries = [json.loads(l) for l in f if l.strip()]
    events = [e["event"] for e in entries]
    assert "tip_status_change" in events
    sl_entries = [e for e in entries if e.get("to_status") == "SL_Hit"]
    assert len(sl_entries) >= 1


def test_analyst_cancel_logged(tmp_store):
    engine = StatusEngine(store=tmp_store)
    engine.register_tip("INFY", 1780.0, 1755.0, 1810.0, 1845.0)
    engine.emergency_cancel("INFY", "Test reason", "analyst1")

    with open(tmp_store.audit_log_path) as f:
        entries = [json.loads(l) for l in f if l.strip()]
    cancel_entries = [
        e for e in entries
        if e.get("to_status") == "Emergency_Cancelled"
    ]
    assert cancel_entries
    assert cancel_entries[-1]["analyst_id"] == "analyst1"


# ── Feed Guard ────────────────────────────────────────────────────────────────

def test_feed_guard_no_tick_is_stale():
    guard = FeedGuard()
    assert guard.data_status() == "stale"
    assert not guard.is_feed_fresh()


def test_feed_guard_fresh_after_tick():
    guard = FeedGuard()
    guard.record_tick()
    assert guard.data_status() == "fresh"
    assert guard.is_feed_fresh()


def test_feed_guard_delayed():
    guard = FeedGuard(fresh_threshold=1, delayed_threshold=10)
    past = datetime.now(IST) - timedelta(seconds=5)
    guard.record_tick(at=past)
    assert guard.data_status() == "delayed"
    assert not guard.is_feed_fresh()


def test_feed_guard_stale():
    guard = FeedGuard(fresh_threshold=1, delayed_threshold=3)
    past = datetime.now(IST) - timedelta(seconds=10)
    guard.record_tick(at=past)
    assert guard.data_status() == "stale"


def test_feed_guard_banner_text_stale():
    guard = FeedGuard(fresh_threshold=1, delayed_threshold=3)
    past = datetime.now(IST) - timedelta(seconds=10)
    guard.record_tick(at=past)
    banner = guard.banner_text()
    assert banner is not None
    assert "stale" in banner.lower()


def test_feed_guard_no_banner_when_fresh():
    guard = FeedGuard()
    guard.record_tick()
    assert guard.banner_text() is None


# ── Analyst Alert Queue ───────────────────────────────────────────────────────

def test_raise_alert_pending(tmp_store):
    queue = AnalystAlertQueue(store=tmp_store)
    aid = queue.raise_alert("RELIANCE", AlertType.CAUTION, "RSI overbought")
    assert len(queue.pending()) == 1
    alert = queue.get(aid)
    assert alert.decision == AlertDecision.PENDING
    assert alert.symbol == "RELIANCE"


def test_approve_alert(tmp_store):
    queue = AnalystAlertQueue(store=tmp_store)
    aid = queue.raise_alert("RELIANCE", AlertType.EXIT_ADVISORY, "Momentum fading")
    queue.approve(aid, "analyst1", "Agreed")
    alert = queue.get(aid)
    assert alert.decision == AlertDecision.APPROVED
    assert alert.analyst_id == "analyst1"


def test_reject_alert(tmp_store):
    queue = AnalystAlertQueue(store=tmp_store)
    aid = queue.raise_alert("INFY", AlertType.CANCEL, "News item")
    queue.reject(aid, "analyst2", "False signal")
    alert = queue.get(aid)
    assert alert.decision == AlertDecision.REJECTED


def test_double_decide_raises(tmp_store):
    queue = AnalystAlertQueue(store=tmp_store)
    aid = queue.raise_alert("RELIANCE", AlertType.CAUTION, "Test")
    queue.approve(aid, "analyst1")
    with pytest.raises(ValueError):
        queue.reject(aid, "analyst1")


def test_alert_logged_to_audit(tmp_store):
    queue = AnalystAlertQueue(store=tmp_store)
    aid = queue.raise_alert("RELIANCE", AlertType.CAUTION, "Volume alert")
    queue.approve(aid, "analyst1", "Looks valid")

    with open(tmp_store.audit_log_path) as f:
        entries = [json.loads(l) for l in f if l.strip()]
    raised   = [e for e in entries if e.get("event") == "analyst_alert_raised"]
    decided  = [e for e in entries if e.get("event") == "analyst_alert_decided"]
    assert raised
    assert decided
    assert decided[-1]["decision"] == "Approved"


# ── Push Notifications ────────────────────────────────────────────────────────

def test_notification_sent_logged(monkeypatch):
    svc = NotificationService()
    # No FIREBASE_SERVER_KEY → stub mode
    result = svc.send("RELIANCE", "triggered", price=2851.0, sl=2810.0, target1=2890.0)
    assert result is True
    assert len(svc.sent_log) == 1
    assert svc.sent_log[0]["data"]["event"] == "triggered"


def test_quiet_period_suppresses_non_critical(monkeypatch):
    svc = NotificationService()
    # Patch datetime.now to return 3:20 PM IST
    quiet_time = datetime.now(IST).replace(hour=15, minute=20)
    with patch("findata.live.notifications.datetime") as mock_dt:
        mock_dt.now.return_value = quiet_time
        result = svc.send("RELIANCE", "caution", reason="test")
    assert result is False


def test_quiet_period_allows_square_off(monkeypatch):
    svc = NotificationService()
    quiet_time = datetime.now(IST).replace(hour=15, minute=20)
    with patch("findata.live.notifications.datetime") as mock_dt:
        mock_dt.now.return_value = quiet_time
        result = svc.send("RELIANCE", "square_off")
    assert result is True


def test_non_critical_cap():
    svc = NotificationService()
    for _ in range(3):
        svc.send("RELIANCE", "caution", reason="test")
    # 4th should be suppressed
    result = svc.send("RELIANCE", "caution", reason="test")
    assert result is False


# ── Transition callbacks ──────────────────────────────────────────────────────

def test_transition_callback_fires(engine):
    fired: list = []
    engine.add_transition_callback(lambda tr: fired.append(tr))
    engine.on_price_tick("RELIANCE", 2851.0, 100_000, ist_dt(9, 35))
    assert any(tr.to_status == TipStatus.TRIGGERED for tr in fired)


# ── Snapshot / load roundtrip ─────────────────────────────────────────────────

def test_snapshot_roundtrip(engine):
    engine.on_price_tick("RELIANCE", 2851.0, 100_000, ist_dt(9, 35))
    snap = engine.snapshot()
    assert snap["RELIANCE"]["status"] == TipStatus.TRIGGERED.value

    engine2 = StatusEngine()
    engine2.load_from_state({"locked_tips": snap})
    assert engine2.get_status("RELIANCE") == TipStatus.TRIGGERED

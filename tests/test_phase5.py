"""Phase 5 tests — Risk Engine, Stage 1, Stage 2, audit log integration."""

import json
import tempfile
from datetime import date, datetime
from pathlib import Path

import pytest

from findata.storage import FileStore
from findata.risk.engine import RiskEngine, GeneratedTip
from findata.publisher.stage1 import Stage1Publisher
from findata.publisher.stage2 import Stage2Publisher


# ── Fixtures ──────────────────────────────────────────────────────────────

@pytest.fixture
def tmp_store(tmp_path):
    return FileStore(
        base_dir=str(tmp_path / "data"),
        state_dir=str(tmp_path / "state"),
        audit_log=str(tmp_path / "logs/audit.jsonl"),
    )


@pytest.fixture
def engine(tmp_store):
    return RiskEngine(tmp_store)


@pytest.fixture
def stage1(tmp_store):
    return Stage1Publisher(tmp_store)


@pytest.fixture
def stage2(tmp_store):
    return Stage2Publisher(tmp_store)


@pytest.fixture
def td():
    return date(2026, 1, 15)


MOCK_STOCKS = [
    {"symbol": "RELIANCE",  "news_score": 0.3, "global_score": 0.4, "derivatives_score": 0.5, "technical_score": 0.6,
     "quality_status": "Pass", "quality_score": 82, "next_event": "Q3 Jan 15", "overnight_move_pct": 0.8, "atr_pct": 1.1},
    {"symbol": "TCS",       "news_score": 0.5, "global_score": 0.6, "derivatives_score": 0.3, "technical_score": 0.4,
     "quality_status": "Pass", "quality_score": 91, "next_event": "Q3 Jan 9",  "overnight_move_pct": 0.3, "atr_pct": 0.9},
    {"symbol": "ZEEL",      "news_score":-0.6, "global_score": 0.1, "derivatives_score":-0.4, "technical_score":-0.5,
     "quality_status": "Caution", "quality_score": 45, "next_event": "Board Jan 10", "overnight_move_pct": 0.2, "atr_pct": 2.1},
    {"symbol": "BLOCKED",   "news_score": 0.9, "global_score": 0.9, "derivatives_score": 0.9, "technical_score": 0.9,
     "quality_status": "Block", "quality_score": 20, "next_event": "None", "overnight_move_pct": 0.1, "atr_pct": 0.5},
    {"symbol": "CHASER",    "news_score": 0.5, "global_score": 0.5, "derivatives_score": 0.5, "technical_score": 0.5,
     "quality_status": "Pass", "quality_score": 75, "next_event": "None", "overnight_move_pct": 5.0, "atr_pct": 1.0},
]


# ══════════════════════════════════════════════════════════════════════════
# Risk Engine
# ══════════════════════════════════════════════════════════════════════════

class TestRiskEngine:
    def test_composite_score_all_modules(self, engine):
        scores = {"news": 0.4, "global": 0.3, "derivatives": 0.5, "technical": 0.6}
        c = engine.compute_composite_score(scores)
        assert 0 < c < 1

    def test_composite_score_missing_module(self, engine):
        scores = {"news": 0.4, "technical": 0.6}
        c = engine.compute_composite_score(scores)
        assert 0 < c < 1  # Normalised over available modules

    def test_composite_score_all_negative(self, engine):
        scores = {"news": -0.5, "global": -0.3, "derivatives": -0.4, "technical": -0.6}
        c = engine.compute_composite_score(scores)
        assert c < 0

    def test_blocked_quality_excluded(self, engine, td):
        tips = engine.generate_tips(td, MOCK_STOCKS)
        symbols = [t.symbol for t in tips]
        assert "BLOCKED" not in symbols

    def test_dont_chase_excluded(self, engine, td):
        tips = engine.generate_tips(td, MOCK_STOCKS)
        symbols = [t.symbol for t in tips]
        assert "CHASER" not in symbols

    def test_bearish_goes_to_avoid(self, engine, td):
        tips = engine.generate_tips(td, MOCK_STOCKS)
        avoid = [t for t in tips if t.avoid]
        assert any(t.symbol == "ZEEL" for t in avoid)

    def test_bullish_tips_generated(self, engine, td):
        tips = engine.generate_tips(td, MOCK_STOCKS)
        bullish = [t for t in tips if not t.avoid]
        assert len(bullish) >= 1

    def test_daily_cap_respected(self, engine, td):
        # Generate many identical bullish stocks
        many = [
            {"symbol": f"STOCK{i}", "news_score": 0.5, "global_score": 0.5,
             "derivatives_score": 0.5, "technical_score": 0.5,
             "quality_status": "Pass", "quality_score": 80, "next_event": "None",
             "overnight_move_pct": 0.5, "atr_pct": 1.0}
            for i in range(20)
        ]
        tips = engine.generate_tips(td, many)
        bullish = [t for t in tips if not t.avoid]
        assert len(bullish) <= 8  # DAILY_TIP_CAP

    def test_regime_filter_bullish(self, engine):
        regime = engine.regime_filter(2000, 0.5, 0.4)
        assert regime["bias"] == "BULLISH"
        assert not regime["no_trade_today"]

    def test_regime_filter_no_trade(self, engine):
        regime = engine.regime_filter(-3000, -0.6, -0.5)
        assert regime["no_trade_today"]

    def test_regime_filter_bearish_reduces_cap(self, engine):
        regime = engine.regime_filter(-2000, -0.4, -0.3)
        assert regime["tip_multiplier"] < 1.0

    def test_tip_to_dict(self, engine, td):
        tips = engine.generate_tips(td, MOCK_STOCKS)
        for t in tips:
            d = t.to_dict()
            assert "symbol" in d
            assert "composite_score" in d


# ══════════════════════════════════════════════════════════════════════════
# Stage 1 Publisher
# ══════════════════════════════════════════════════════════════════════════

class TestStage1Publisher:
    def _make_candidates(self):
        return [
            {"symbol": "RELIANCE", "bias": "Bullish", "confidence": "High confidence",
             "quality_status": "Pass", "quality_score": 82, "composite_score": 0.45,
             "reason": "Strong technicals.", "invalid_if": "Gaps down.", "next_event": "None"},
            {"symbol": "TCS", "bias": "Bullish", "confidence": "Medium",
             "quality_status": "Pass", "quality_score": 91, "composite_score": 0.38,
             "reason": "IT momentum.", "invalid_if": "Nifty breaks.", "next_event": "Q3 Jan 9"},
        ]

    def test_set_candidates(self, stage1, tmp_store, td):
        candidates = self._make_candidates()
        stage1.set_candidates(td, candidates)
        status = stage1.get_status(td)
        assert status["status"] == "awaiting_approval"
        assert len(status["candidates"]) == 2

    def test_approve_stock(self, stage1, tmp_store, td):
        stage1.set_candidates(td, self._make_candidates())
        stage1.approve_stock(td, "RELIANCE", "analyst_1", "looks good")
        status = stage1.get_status(td)
        approved = [c for c in status["candidates"] if c["symbol"] == "RELIANCE"]
        assert approved[0]["decision"] == "approved"

    def test_reject_stock(self, stage1, tmp_store, td):
        stage1.set_candidates(td, self._make_candidates())
        stage1.reject_stock(td, "TCS", "analyst_1", "results tomorrow")
        status = stage1.get_status(td)
        rejected = [c for c in status["candidates"] if c["symbol"] == "TCS"]
        assert rejected[0]["decision"] == "rejected"

    def test_publish_watchlist_success(self, stage1, tmp_store, td):
        stage1.set_candidates(td, self._make_candidates())
        stage1.approve_stock(td, "RELIANCE", "analyst_1")
        result = stage1.publish_watchlist(td, "analyst_1")
        assert result["published"]
        assert result["count"] == 1

    def test_publish_fail_closed(self, stage1, tmp_store, td):
        stage1.set_candidates(td, self._make_candidates())
        # No approvals
        result = stage1.publish_watchlist(td, "analyst_1")
        assert not result["published"]
        assert result["reason"] == "no_approval"

    def test_publish_audits_logged(self, stage1, tmp_store, td):
        stage1.set_candidates(td, self._make_candidates())
        stage1.approve_stock(td, "RELIANCE", "analyst_1")
        stage1.publish_watchlist(td, "analyst_1")
        records = tmp_store.read_audit_log()
        events = [r["event"] for r in records]
        assert "stage1_candidates_set" in events
        assert "stage1_stock_approved" in events
        assert "stage1_watchlist_published" in events

    def test_approve_unknown_symbol_raises(self, stage1, tmp_store, td):
        stage1.set_candidates(td, self._make_candidates())
        with pytest.raises(ValueError):
            stage1.approve_stock(td, "UNKNOWN", "analyst_1")


# ══════════════════════════════════════════════════════════════════════════
# Stage 2 Publisher
# ══════════════════════════════════════════════════════════════════════════

class TestStage2Publisher:
    def _setup_stage1(self, stage1, tmp_store, td):
        candidates = [
            {"symbol": "RELIANCE", "bias": "Bullish", "confidence": "High confidence",
             "quality_status": "Pass", "quality_score": 82, "composite_score": 0.45,
             "reason": "Strong technicals.", "invalid_if": "Gaps down.", "next_event": "None",
             "atr": 30.0, "pivot": 2780.0, "r1": 2810.0, "r2": 2850.0, "s1": 2760.0,
             "prev_close": 2800.0, "planned_reward_pts": 45.0},
        ]
        stage1.set_candidates(td, candidates)
        stage1.approve_stock(td, "RELIANCE", "analyst_1")
        stage1.publish_watchlist(td, "analyst_1")

    def test_auto_publish_confirms_valid_iep(self, stage2, stage1, tmp_store, td):
        self._setup_stage1(stage1, tmp_store, td)
        iep_data = {"RELIANCE": 2802.0}
        result = stage2.run_auto_publish(td, iep_data)
        assert len(result["confirmed"]) == 1
        assert result["confirmed"][0]["symbol"] == "RELIANCE"

    def test_auto_publish_missing_iep_cancels(self, stage2, stage1, tmp_store, td):
        self._setup_stage1(stage1, tmp_store, td)
        result = stage2.run_auto_publish(td, {})
        assert len(result["cancelled"]) == 1
        assert "iep_missing" in result["cancelled"][0]["reason"]

    def test_auto_publish_adverse_gap_cancels(self, stage2, stage1, tmp_store, td):
        self._setup_stage1(stage1, tmp_store, td)
        # 3% gap down — adverse for bullish
        iep_data = {"RELIANCE": 2716.0}  # ~3% below 2800
        result = stage2.run_auto_publish(td, iep_data)
        assert len(result["cancelled"]) == 1

    def test_locked_tip_has_levels(self, stage2, stage1, tmp_store, td):
        self._setup_stage1(stage1, tmp_store, td)
        result = stage2.run_auto_publish(td, {"RELIANCE": 2802.0})
        state = tmp_store.read_state(td)
        locked = state["locked_tips"]
        assert len(locked) == 1
        tip = locked[0]
        assert tip["entry"] > 0
        assert tip["stop_loss"] > 0
        assert tip["target1"] > tip["entry"]
        assert tip["rr_ratio"] >= 1.5

    def test_emergency_cancel_tip(self, stage2, stage1, tmp_store, td):
        self._setup_stage1(stage1, tmp_store, td)
        stage2.run_auto_publish(td, {"RELIANCE": 2802.0})
        result = stage2.emergency_cancel_tip(td, "RELIANCE", "analyst_1", "breaking news")
        assert result["cancelled"]
        state = tmp_store.read_state(td)
        tip = state["locked_tips"][0]
        assert tip["status"] == "Emergency cancelled"
        assert tip["emergency_cancel_reason"] == "breaking news"

    def test_emergency_cancel_day(self, stage2, stage1, tmp_store, td):
        self._setup_stage1(stage1, tmp_store, td)
        stage2.run_auto_publish(td, {"RELIANCE": 2802.0})
        result = stage2.emergency_cancel_day(td, "analyst_1", "market circuit")
        assert result["day_cancelled"]
        state = tmp_store.read_state(td)
        assert state["day_kill_switch"]

    def test_kill_switch_blocks_subsequent_publish(self, stage2, stage1, tmp_store, td):
        self._setup_stage1(stage1, tmp_store, td)
        stage2.emergency_cancel_day(td, "analyst_1", "pre-kill")
        result = stage2.run_auto_publish(td, {"RELIANCE": 2802.0})
        assert result["reason"] == "day_kill_switch_active"

    def test_all_actions_audited(self, stage2, stage1, tmp_store, td):
        self._setup_stage1(stage1, tmp_store, td)
        stage2.run_auto_publish(td, {"RELIANCE": 2802.0})
        stage2.emergency_cancel_tip(td, "RELIANCE", "analyst_1", "test cancel")
        records = tmp_store.read_audit_log()
        events = [r["event"] for r in records]
        assert "stage2_auto_published" in events
        assert "emergency_cancel_tip" in events

    def test_disclaimer_on_locked_tip(self, stage2, stage1, tmp_store, td):
        self._setup_stage1(stage1, tmp_store, td)
        stage2.run_auto_publish(td, {"RELIANCE": 2802.0})
        state = tmp_store.read_state(td)
        tip = state["locked_tips"][0]
        assert "high risk" in tip.get("disclaimer", "").lower()
        assert "Paper" in tip.get("mode_banner", "")

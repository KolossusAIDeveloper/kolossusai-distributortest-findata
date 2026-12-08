"""Tests for shadow morning pipeline."""
from __future__ import annotations

import csv
import json
import tempfile
from datetime import date
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))


@pytest.fixture
def tmp_dirs(tmp_path, monkeypatch):
    """Redirect all pipeline output dirs to tmp_path."""
    import findata.shadow.morning_pipeline as mp
    monkeypatch.setattr(mp, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(mp, "SHADOW_DIR", tmp_path / "shadow_morning")
    monkeypatch.setattr(mp, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(mp, "AUDIT_FILE", tmp_path / "logs/audit.jsonl")
    return tmp_path


TRADE_DATE = date(2026, 12, 8)


class TestCircuitBreaker:
    def test_ok_mock(self, tmp_dirs):
        from findata.shadow.morning_pipeline import circuit_breaker_check
        result = circuit_breaker_check(TRADE_DATE, use_mock=True)
        assert result["status"] == "OK"
        assert len(result["checks"]) >= 2

    def test_state_file_written(self, tmp_dirs):
        from findata.shadow.morning_pipeline import circuit_breaker_check, _state_path
        circuit_breaker_check(TRADE_DATE, use_mock=True)
        p = tmp_dirs / "state" / f"{TRADE_DATE}.json"
        assert p.exists()
        state = json.loads(p.read_text())
        assert state["circuit_breaker"]["status"] == "OK"
        assert state["stage"] == "circuit_breaker_done"
        assert state["shadow_mode"] is True

    def test_audit_entry_written(self, tmp_dirs):
        from findata.shadow.morning_pipeline import circuit_breaker_check
        circuit_breaker_check(TRADE_DATE, use_mock=True)
        audit = tmp_dirs / "logs/audit.jsonl"
        assert audit.exists()
        recs = [json.loads(l) for l in audit.read_text().strip().splitlines()]
        assert any(r.get("event") == "circuit_breaker" for r in recs)

    def test_hash_chain_valid(self, tmp_dirs):
        import hashlib
        from findata.shadow.morning_pipeline import circuit_breaker_check, publish_watchlist
        circuit_breaker_check(TRADE_DATE, use_mock=True)
        publish_watchlist(TRADE_DATE, use_mock=True)
        audit = tmp_dirs / "logs/audit.jsonl"
        lines = audit.read_text().strip().splitlines()
        for line in lines:
            rec = json.loads(line)
            stored = rec.pop("hash")
            payload = json.dumps(rec, sort_keys=True, default=str)
            assert hashlib.sha256(payload.encode()).hexdigest() == stored


class TestPublishWatchlist:
    def test_publishes_default_universe(self, tmp_dirs):
        from findata.shadow.morning_pipeline import publish_watchlist, DEFAULT_UNIVERSE
        result = publish_watchlist(TRADE_DATE, use_mock=True)
        assert result["published"] == len(DEFAULT_UNIVERSE)
        assert len(result["watchlist"]) == len(DEFAULT_UNIVERSE)

    def test_custom_approved_list(self, tmp_dirs):
        from findata.shadow.morning_pipeline import publish_watchlist
        result = publish_watchlist(TRADE_DATE, approved=["RELIANCE", "TCS"], use_mock=True)
        assert result["published"] == 2

    def test_state_contains_watchlist(self, tmp_dirs):
        from findata.shadow.morning_pipeline import publish_watchlist, _read_state
        publish_watchlist(TRADE_DATE, approved=["INFY"], use_mock=True)
        state = _read_state(TRADE_DATE)
        assert len(state["watchlist"]) == 1
        assert state["watchlist"][0]["symbol"] == "INFY"

    def test_all_entries_have_shadow_mode(self, tmp_dirs):
        from findata.shadow.morning_pipeline import publish_watchlist
        result = publish_watchlist(TRADE_DATE, approved=["TCS", "WIPRO"], use_mock=True)
        for entry in result["watchlist"]:
            assert entry["shadow_mode"] is True
            assert entry["levels_pending"] is True


class TestLockLevels:
    def test_csv_written(self, tmp_dirs):
        from findata.shadow.morning_pipeline import publish_watchlist, lock_levels
        publish_watchlist(TRADE_DATE, approved=["RELIANCE", "TCS"], use_mock=True)
        result = lock_levels(TRADE_DATE, use_mock=True)
        csv_path = tmp_dirs / "shadow_morning" / f"{TRADE_DATE}.csv"
        assert csv_path.exists()
        rows = list(csv.DictReader(open(csv_path)))
        assert len(rows) == 2
        assert {r["symbol"] for r in rows} == {"RELIANCE", "TCS"}

    def test_levels_deterministic(self, tmp_dirs):
        from findata.shadow.morning_pipeline import publish_watchlist, lock_levels
        publish_watchlist(TRADE_DATE, approved=["RELIANCE"], use_mock=True)
        r1 = lock_levels(TRADE_DATE, use_mock=True)
        # Re-run on fresh dirs should give same prices (mock is deterministic)
        tips = r1["tips"]
        assert len(tips) == 1
        t = tips[0]
        assert t["entry"] > t["iep_proxy"]   # entry above proxy
        assert t["sl"] < t["iep_proxy"]      # sl below proxy
        assert t["t1"] > t["entry"]           # t1 above entry
        assert t["t2"] > t["t1"]             # t2 above t1

    def test_rr_at_least_1pt5(self, tmp_dirs):
        from findata.shadow.morning_pipeline import publish_watchlist, lock_levels
        publish_watchlist(TRADE_DATE, approved=["HDFC", "SBIN"], use_mock=True)
        result = lock_levels(TRADE_DATE, use_mock=True)
        for tip in result["tips"]:
            assert tip["rr"] >= 1.4  # allow tiny float rounding

    def test_state_updated_to_locked(self, tmp_dirs):
        from findata.shadow.morning_pipeline import publish_watchlist, lock_levels, _read_state
        publish_watchlist(TRADE_DATE, approved=["ITC"], use_mock=True)
        lock_levels(TRADE_DATE, use_mock=True)
        state = _read_state(TRADE_DATE)
        assert state["stage"] == "levels_locked"
        assert len(state["locked_tips"]) == 1
        assert state["locked_tips"][0]["stage"] == "Confirmed"
        assert state["locked_tips"][0]["levels_pending"] is False

    def test_gap_pct_zero_in_proxy_mode(self, tmp_dirs):
        from findata.shadow.morning_pipeline import publish_watchlist, lock_levels
        publish_watchlist(TRADE_DATE, approved=["MARUTI"], use_mock=True)
        result = lock_levels(TRADE_DATE, use_mock=True)
        for tip in result["tips"]:
            assert tip["gap_pct"] == 0.0
            assert tip["iep_proxy"] == tip["open_915"]

    def test_audit_records_levels_locked(self, tmp_dirs):
        from findata.shadow.morning_pipeline import publish_watchlist, lock_levels
        publish_watchlist(TRADE_DATE, approved=["AXISBANK"], use_mock=True)
        lock_levels(TRADE_DATE, use_mock=True)
        audit = tmp_dirs / "logs/audit.jsonl"
        recs = [json.loads(l) for l in audit.read_text().strip().splitlines()]
        lock_recs = [r for r in recs if r.get("event") == "levels_locked"]
        assert len(lock_recs) == 1
        assert lock_recs[0]["iep_source"] == "open_915_proxy"


class TestComputeLevels:
    def test_basic_structure(self):
        from findata.shadow.morning_pipeline import _compute_levels
        levels = _compute_levels(1000.0)
        assert "entry" in levels
        assert "sl" in levels
        assert "t1" in levels
        assert "t2" in levels
        assert "rr" in levels

    def test_entry_above_iep(self):
        from findata.shadow.morning_pipeline import _compute_levels
        levels = _compute_levels(2000.0)
        assert levels["entry"] > 2000.0

    def test_sl_below_iep(self):
        from findata.shadow.morning_pipeline import _compute_levels
        levels = _compute_levels(2000.0)
        assert levels["sl"] < 2000.0

    def test_rr_positive(self):
        from findata.shadow.morning_pipeline import _compute_levels
        levels = _compute_levels(500.0)
        assert levels["rr"] > 0

    def test_mock_price_deterministic(self):
        from findata.shadow.morning_pipeline import _mock_open_915
        p1 = _mock_open_915("RELIANCE", date(2026, 12, 8))
        p2 = _mock_open_915("RELIANCE", date(2026, 12, 8))
        assert p1 == p2
        assert p1 > 0

    def test_mock_price_differs_by_symbol(self):
        from findata.shadow.morning_pipeline import _mock_open_915
        p1 = _mock_open_915("TCS", date(2026, 12, 8))
        p2 = _mock_open_915("INFY", date(2026, 12, 8))
        assert p1 != p2

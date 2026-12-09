"""
Phase 1A core tests.
Tests: storage layer, mock adapter, ingestor, price adjuster, sanity checker, audit log.
"""

import json
import shutil
import tempfile
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

# Skip all Parquet-dependent tests when pyarrow is not installed (sandbox env).
# These tests pass in Docker where requirements.txt is fully installed.
pyarrow = pytest.importorskip("pyarrow", reason="pyarrow not installed — skipping Parquet tests")

from findata.storage.file_store import FileStore
from findata.adapters.mock_adapter import MockAdapter
from findata.ingest.nse_eod import NSEEODIngestor
from findata.adjust.price_adjust import PriceAdjuster
from findata.checks.sanity import SanityChecker


@pytest.fixture
def tmp_store(tmp_path):
    return FileStore(
        base_dir=str(tmp_path / "data"),
        state_dir=str(tmp_path / "state"),
        audit_log=str(tmp_path / "logs" / "audit.jsonl"),
    )


@pytest.fixture
def trade_date():
    return date(2026, 12, 4)


# ─── FileStore ─────────────────────────────────────────────────────────────

class TestFileStore:
    def test_parquet_roundtrip(self, tmp_store, trade_date):
        df = pd.DataFrame({"SYMBOL": ["TCS", "INFY"], "CLOSE": [4100.0, 1850.0]})
        tmp_store.write_parquet("bhavcopy", trade_date, df)
        result = tmp_store.read_parquet("bhavcopy", trade_date)
        assert result is not None
        assert len(result) == 2
        assert list(result["SYMBOL"]) == ["TCS", "INFY"]

    def test_parquet_no_silent_overwrite(self, tmp_store, trade_date):
        df = pd.DataFrame({"SYMBOL": ["TCS"], "CLOSE": [4100.0]})
        tmp_store.write_parquet("bhavcopy", trade_date, df)
        with pytest.raises(FileExistsError):
            tmp_store.write_parquet("bhavcopy", trade_date, df)

    def test_parquet_missing_returns_none(self, tmp_store):
        result = tmp_store.read_parquet("bhavcopy", date(2000, 1, 1))
        assert result is None

    def test_state_atomic_write_read(self, tmp_store, trade_date):
        state = {"trade_date": str(trade_date), "kill_switch": False, "watchlist": ["RELIANCE"]}
        tmp_store.write_state(trade_date, state)
        result = tmp_store.read_state(trade_date)
        assert result["kill_switch"] is False
        assert "RELIANCE" in result["watchlist"]
        assert "_last_updated" in result

    def test_state_update_merge(self, tmp_store, trade_date):
        tmp_store.write_state(trade_date, {"stage": "init", "kill_switch": False})
        tmp_store.update_state(trade_date, {"stage": "ingest_done"})
        result = tmp_store.read_state(trade_date)
        assert result["stage"] == "ingest_done"
        assert result["kill_switch"] is False

    def test_state_missing_returns_empty(self, tmp_store):
        result = tmp_store.read_state(date(2000, 1, 1))
        assert result == {}

    def test_dataset_dates(self, tmp_store, trade_date):
        df = pd.DataFrame({"X": [1]})
        d1 = trade_date
        d2 = trade_date + timedelta(days=1)
        tmp_store.write_parquet("test_ds", d1, df)
        tmp_store.write_parquet("test_ds", d2, df)
        dates = tmp_store.dataset_dates("test_ds")
        assert d1 in dates
        assert d2 in dates


# ─── Audit Log ─────────────────────────────────────────────────────────────

class TestAuditLog:
    def test_append_and_read(self, tmp_store):
        tmp_store.append_audit({"event": "test_event", "value": 42})
        records = tmp_store.read_audit_log()
        assert len(records) == 1
        assert records[0]["event"] == "test_event"
        assert "hash" in records[0]
        assert "prev_hash" in records[0]
        assert "seq" in records[0]

    def test_hash_chain_valid(self, tmp_store):
        for i in range(5):
            tmp_store.append_audit({"event": f"event_{i}", "i": i})
        result = tmp_store.verify_audit_log()
        assert result["valid"] is True
        assert result["total_records"] == 5
        assert result["broken_at_seq"] is None

    def test_genesis_hash(self, tmp_store):
        tmp_store.append_audit({"event": "first"})
        records = tmp_store.read_audit_log()
        assert records[0]["prev_hash"] == "0" * 64

    def test_chain_links(self, tmp_store):
        tmp_store.append_audit({"event": "a"})
        tmp_store.append_audit({"event": "b"})
        records = tmp_store.read_audit_log()
        assert records[1]["prev_hash"] == records[0]["hash"]

    def test_tamper_detection(self, tmp_store, tmp_path):
        for i in range(3):
            tmp_store.append_audit({"event": f"e{i}"})

        log_path = tmp_path / "logs" / "audit.jsonl"
        lines = log_path.read_text().splitlines()
        # Tamper with second record
        rec = json.loads(lines[1])
        rec["event"] = "TAMPERED"
        lines[1] = json.dumps(rec)
        log_path.write_text("\n".join(lines) + "\n")

        result = tmp_store.verify_audit_log()
        assert result["valid"] is False
        assert len(result["errors"]) > 0

    def test_empty_log_valid(self, tmp_store):
        result = tmp_store.verify_audit_log()
        assert result["valid"] is True
        assert result["total_records"] == 0


# ─── MockAdapter ───────────────────────────────────────────────────────────

class TestMockAdapter:
    def test_bhavcopy_shape(self, trade_date):
        adapter = MockAdapter()
        df, meta = adapter.fetch_bhavcopy(trade_date)
        assert df is not None
        assert len(df) == 20
        assert "SYMBOL" in df.columns
        assert "CLOSE" in df.columns
        assert meta["error"] is None
        assert meta["stale"] is False

    def test_bhavcopy_deterministic(self, trade_date):
        adapter = MockAdapter()
        df1, _ = adapter.fetch_bhavcopy(trade_date)
        df2, _ = adapter.fetch_bhavcopy(trade_date)
        assert df1["CLOSE"].tolist() == df2["CLOSE"].tolist()

    def test_ohlc_consistency(self, trade_date):
        adapter = MockAdapter()
        df, _ = adapter.fetch_bhavcopy(trade_date)
        assert (df["HIGH"] >= df["LOW"]).all()
        assert (df["HIGH"] >= df["OPEN"]).all()
        assert (df["HIGH"] >= df["CLOSE"]).all()
        assert (df["LOW"] <= df["OPEN"]).all()
        assert (df["LOW"] <= df["CLOSE"]).all()

    def test_fii_dii(self, trade_date):
        adapter = MockAdapter()
        df, meta = adapter.fetch_fii_dii(trade_date)
        assert df is not None
        assert set(df["CATEGORY"].tolist()) == {"FII", "DII"}

    def test_fo_bhavcopy(self, trade_date):
        adapter = MockAdapter()
        df, _ = adapter.fetch_fo_bhavcopy(trade_date)
        assert df is not None
        assert "OPEN_INT" in df.columns

    def test_all_adapters_return_dataframes(self, trade_date):
        adapter = MockAdapter()
        for fetch_fn in [
            adapter.fetch_bhavcopy,
            adapter.fetch_fo_bhavcopy,
            adapter.fetch_fii_dii,
            adapter.fetch_participant_oi,
            adapter.fetch_bulk_block,
            adapter.fetch_corporate_actions,
            adapter.fetch_ban_list,
            adapter.fetch_asm_gsm,
        ]:
            df, meta = fetch_fn(trade_date)
            assert isinstance(df, pd.DataFrame)
            assert meta["error"] is None


# ─── NSEEODIngestor ────────────────────────────────────────────────────────

class TestNSEEODIngestor:
    def test_ingest_date_ok(self, tmp_store, trade_date):
        adapter = MockAdapter()
        ingestor = NSEEODIngestor(adapter, tmp_store)
        result = ingestor.ingest_date(trade_date)
        assert result["success"] is True
        assert result["date"] == trade_date.isoformat()

    def test_ingest_writes_parquet(self, tmp_store, trade_date):
        adapter = MockAdapter()
        ingestor = NSEEODIngestor(adapter, tmp_store)
        ingestor.ingest_date(trade_date)
        df = tmp_store.read_parquet("bhavcopy", trade_date)
        assert df is not None
        assert len(df) > 0

    def test_ingest_skip_cached(self, tmp_store, trade_date):
        adapter = MockAdapter()
        ingestor = NSEEODIngestor(adapter, tmp_store)
        result1 = ingestor.ingest_date(trade_date)
        result2 = ingestor.ingest_date(trade_date)
        # Second run should skip all datasets (empty datasets report ok_empty on first run, skipped on second)
        for ds, v in result2["results"].items():
            assert v["status"] in ("skipped", "ok_empty")

    def test_ingest_logs_audit(self, tmp_store, trade_date):
        adapter = MockAdapter()
        ingestor = NSEEODIngestor(adapter, tmp_store)
        ingestor.ingest_date(trade_date)
        records = tmp_store.read_audit_log()
        events = [r["event"] for r in records]
        assert "eod_ingest" in events

    def test_missing_datasets(self, tmp_store, trade_date):
        adapter = MockAdapter()
        ingestor = NSEEODIngestor(adapter, tmp_store)
        missing = ingestor.missing_datasets(trade_date)
        assert "bhavcopy" in missing
        ingestor.ingest_date(trade_date)
        missing_after = ingestor.missing_datasets(trade_date)
        assert "bhavcopy" not in missing_after


# ─── PriceAdjuster ─────────────────────────────────────────────────────────

class TestPriceAdjuster:
    def test_no_actions_factor_one(self):
        adjuster = PriceAdjuster()
        factor = adjuster.compute_factor("RELIANCE", date(2026, 10, 1))
        assert factor == 1.0

    def test_split_factor(self):
        actions = pd.DataFrame([{
            "SYMBOL": "TCS", "ACTION_TYPE": "SPLIT",
            "EX_DATE": "2026-11-15", "RATIO_FROM": 1, "RATIO_TO": 2, "RATIO_BONUS": 0,
            "RECORD_DATE": "2026-11-17"
        }])
        adjuster = PriceAdjuster(actions)
        factor = adjuster.compute_factor("TCS", date(2026, 10, 1))
        assert abs(factor - 0.5) < 1e-9

    def test_bonus_11_factor(self):
        actions = pd.DataFrame([{
            "SYMBOL": "INFY", "ACTION_TYPE": "BONUS",
            "EX_DATE": "2026-11-15", "RATIO_FROM": 1, "RATIO_TO": 1, "RATIO_BONUS": 1,
            "RECORD_DATE": "2026-11-17"
        }])
        adjuster = PriceAdjuster(actions)
        factor = adjuster.compute_factor("INFY", date(2026, 10, 1))
        assert abs(factor - 0.5) < 1e-9

    def test_after_ex_date_no_adjustment(self):
        actions = pd.DataFrame([{
            "SYMBOL": "TCS", "ACTION_TYPE": "SPLIT",
            "EX_DATE": "2026-11-15", "RATIO_FROM": 1, "RATIO_TO": 2, "RATIO_BONUS": 0,
            "RECORD_DATE": "2026-11-17"
        }])
        adjuster = PriceAdjuster(actions)
        # Date after ex-date — no future actions, factor = 1
        factor = adjuster.compute_factor("TCS", date(2026, 12, 1))
        assert factor == 1.0

    def test_adjust_ohlcv(self):
        actions = pd.DataFrame([{
            "SYMBOL": "TCS", "ACTION_TYPE": "SPLIT",
            "EX_DATE": "2026-11-15", "RATIO_FROM": 1, "RATIO_TO": 2, "RATIO_BONUS": 0,
            "RECORD_DATE": "2026-11-17"
        }])
        adjuster = PriceAdjuster(actions)
        df = pd.DataFrame([{
            "SYMBOL": "TCS", "OPEN": 4100.0, "HIGH": 4200.0, "LOW": 4050.0,
            "CLOSE": 4150.0, "PREV_CLOSE": 4080.0, "VOLUME": 1_000_000,
            "DELIVERY_QTY": 500_000, "TRADE_DATE": "2026-10-01"
        }])
        adj = adjuster.adjust_ohlcv(df, "TCS", date(2026, 10, 1))
        assert abs(adj["CLOSE"].iloc[0] - 2075.0) < 0.01
        assert adj["VOLUME"].iloc[0] == 2_000_000
        assert adj["ADJ_FACTOR"].iloc[0] == 0.5

    def test_unrelated_symbol_not_adjusted(self):
        actions = pd.DataFrame([{
            "SYMBOL": "TCS", "ACTION_TYPE": "SPLIT",
            "EX_DATE": "2026-11-15", "RATIO_FROM": 1, "RATIO_TO": 2, "RATIO_BONUS": 0,
            "RECORD_DATE": "2026-11-17"
        }])
        adjuster = PriceAdjuster(actions)
        factor = adjuster.compute_factor("INFY", date(2026, 10, 1))
        assert factor == 1.0


# ─── SanityChecker ─────────────────────────────────────────────────────────

class TestSanityChecker:
    def test_pass_with_good_data(self, tmp_store, trade_date):
        adapter = MockAdapter()
        ingestor = NSEEODIngestor(adapter, tmp_store)
        ingestor.ingest_date(trade_date)

        checker = SanityChecker(tmp_store)
        result = checker.run(trade_date)
        assert result["halt"] is False
        assert result["fail_count"] == 0

    def test_halt_with_missing_bhavcopy(self, tmp_store, trade_date):
        checker = SanityChecker(tmp_store)
        result = checker.run(trade_date)
        assert result["halt"] is True
        assert result["fail_count"] > 0

    def test_nan_detection(self, tmp_store, trade_date):
        df = pd.DataFrame([{
            "SYMBOL": "TCS", "SERIES": "EQ",
            "OPEN": None, "HIGH": 4200.0, "LOW": 4050.0, "CLOSE": 4150.0,
            "PREV_CLOSE": 4080.0, "VOLUME": 100000, "TRADES": 5000,
            "TURNOVER": 415000000.0, "DELIVERY_QTY": 50000,
            "DELIVERY_PCT": 50.0, "SECTOR": "IT", "TRADE_DATE": str(trade_date)
        }])
        tmp_store.write_parquet("bhavcopy", trade_date, df)
        checker = SanityChecker(tmp_store)
        result = checker.run(trade_date)
        nan_checks = [c for c in result["checks"] if "no_nans" in c["name"]]
        assert any(c["status"] == "FAIL" for c in nan_checks)

    def test_logs_audit_on_run(self, tmp_store, trade_date):
        adapter = MockAdapter()
        ingestor = NSEEODIngestor(adapter, tmp_store)
        ingestor.ingest_date(trade_date)
        checker = SanityChecker(tmp_store)
        checker.run(trade_date)
        records = tmp_store.read_audit_log()
        events = [r["event"] for r in records]
        assert "sanity_check" in events

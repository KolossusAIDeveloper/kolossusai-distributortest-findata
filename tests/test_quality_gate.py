"""
Phase 4 — Unit tests for the Company Quality Gate.
All tests use in-memory mock data; no live file I/O or network calls.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import date, timedelta
from pathlib import Path

import pytest

from findata.quality.quality_gate import (
    check_hard_vetoes,
    compute_quality_score,
    quality_status,
    run_quality_gate,
    score_soft_penalties,
)
from findata.quality.filings_monitor import FilingFlags, check_filings


# ── Fixtures ──────────────────────────────────────────────────────────────────

TODAY = date(2026, 12, 8)


def _make_veto_lists(**overrides):
    base = {
        "asm_gsm_symbols": set(),
        "ban_symbols": set(),
        "t2t_symbols": set(),
        "ex_dates": {},
        "upcoming_results": {},
    }
    base.update(overrides)
    return base


def _write_tagged_jsonl(tmp_dir: Path, symbol: str, tags: list, days_ago: int = 1) -> Path:
    ann_dir = tmp_dir / "announcements"
    ann_dir.mkdir(parents=True, exist_ok=True)
    ann_date = TODAY - timedelta(days=days_ago)
    jl_file = ann_dir / f"{ann_date}_tagged.jsonl"
    record = {
        "symbol": symbol.upper(),
        "date": str(ann_date),
        "title": f"Test announcement for {symbol}",
        "tags": tags,
        "is_vetoed": any(t in {"regulatory_action", "fraud_allegation"} for t in tags),
        "summary": "Test summary",
        "source_link": "https://www.nseindia.com/test",
    }
    with open(jl_file, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")
    return ann_dir


# ── Hard veto tests ───────────────────────────────────────────────────────────

class TestHardVetoes:
    def test_asm_listed_stock_is_vetoed(self):
        veto_lists = _make_veto_lists(asm_gsm_symbols={"RCOM"})
        vetoes = check_hard_vetoes("RCOM", TODAY, veto_lists)
        assert any("ASM" in v for v in vetoes)

    def test_gsm_listed_stock_is_vetoed(self):
        veto_lists = _make_veto_lists(asm_gsm_symbols={"SUZLON"})
        vetoes = check_hard_vetoes("SUZLON", TODAY, veto_lists)
        assert len(vetoes) > 0

    def test_fo_ban_stock_is_vetoed(self):
        veto_lists = _make_veto_lists(ban_symbols={"HINDCOPPER"})
        vetoes = check_hard_vetoes("HINDCOPPER", TODAY, veto_lists)
        assert any("ban" in v.lower() for v in vetoes)

    def test_t2t_stock_is_vetoed(self):
        veto_lists = _make_veto_lists(t2t_symbols={"YESBANK"})
        vetoes = check_hard_vetoes("YESBANK", TODAY, veto_lists)
        assert any("T2T" in v or "trade-to-trade" in v.lower() for v in vetoes)

    def test_results_today_is_vetoed(self):
        veto_lists = _make_veto_lists(upcoming_results={"TCS": TODAY})
        vetoes = check_hard_vetoes("TCS", TODAY, veto_lists)
        assert any("Results" in v or "board" in v.lower() for v in vetoes)

    def test_results_tomorrow_is_vetoed(self):
        veto_lists = _make_veto_lists(upcoming_results={"INFY": TODAY + timedelta(days=1)})
        vetoes = check_hard_vetoes("INFY", TODAY, veto_lists)
        assert len(vetoes) > 0

    def test_results_next_week_not_vetoed(self):
        veto_lists = _make_veto_lists(upcoming_results={"WIPRO": TODAY + timedelta(days=7)})
        vetoes = check_hard_vetoes("WIPRO", TODAY, veto_lists)
        assert len(vetoes) == 0

    def test_ex_date_today_is_vetoed(self):
        veto_lists = _make_veto_lists(ex_dates={"HDFC": TODAY})
        vetoes = check_hard_vetoes("HDFC", TODAY, veto_lists)
        assert any("corporate action" in v.lower() or "ex-date" in v.lower() for v in vetoes)

    def test_clean_stock_no_veto(self):
        veto_lists = _make_veto_lists()
        vetoes = check_hard_vetoes("RELIANCE", TODAY, veto_lists)
        assert vetoes == []

    def test_announcement_fraud_veto(self):
        with tempfile.TemporaryDirectory() as tmp:
            ann_dir = _write_tagged_jsonl(Path(tmp), "FRAUDCO", ["regulatory_action", "fraud_allegation"], days_ago=2)
            veto_lists = _make_veto_lists()
            vetoes = check_hard_vetoes("FRAUDCO", TODAY, veto_lists, announcements_cache_dir=str(ann_dir))
            assert any("Filing block" in v for v in vetoes)


# ── Soft penalty tests ────────────────────────────────────────────────────────

class TestSoftPenalties:
    def test_all_clear_fundamentals_no_penalty(self):
        fundamentals = {
            "roe": 20, "roce": 18, "interest_coverage": 10.0, "ocf_to_pat": 1.2,
            "promoter_pledge_pct": 5, "revenue_growth_4q": [8, 9, 10, 11],
            "pat_growth_4q": [10, 12, 13, 14], "ebitda_margin_4q": [25, 25, 26, 26],
            "receivables_days_4q": [30, 31, 31, 31],
        }
        penalty = score_soft_penalties("RELIANCE", fundamentals)
        assert penalty == 0.0

    def test_all_bad_fundamentals_max_penalty(self):
        fundamentals = {
            "roe": 3, "roce": 2, "interest_coverage": 1.0, "ocf_to_pat": 0.2,
            "promoter_pledge_pct": 60, "revenue_growth_4q": [-5, -4, -6, -7],
            "pat_growth_4q": [-10, -8, -12, -15], "ebitda_margin_4q": [20, 18, 15, 12],
            "receivables_days_4q": [30, 32, 36, 42],
            "promoter_stake_change_4q": -5, "fii_mf_holding_change_4q": -5,
        }
        penalty = score_soft_penalties("ADANI", fundamentals)
        assert penalty < -4  # multiple dimensions bad

    def test_no_fundamentals_zero_penalty(self):
        penalty = score_soft_penalties("UNKNOWN", None)
        assert penalty == 0.0

    def test_low_interest_coverage_penalised(self):
        fundamentals = {"interest_coverage": 1.5}
        penalty = score_soft_penalties("TEST", fundamentals)
        assert penalty < 0

    def test_high_promoter_pledge_penalised(self):
        fundamentals = {"promoter_pledge_pct": 60}
        penalty = score_soft_penalties("TEST", fundamentals)
        assert penalty < 0

    def test_poor_ocf_penalised(self):
        fundamentals = {"ocf_to_pat": 0.3}
        penalty = score_soft_penalties("TEST", fundamentals)
        assert penalty < 0

    def test_falling_revenue_two_quarters_penalised(self):
        fundamentals = {"revenue_growth_4q": [5, 4, -2, -3]}
        penalty = score_soft_penalties("TEST", fundamentals)
        assert penalty < 0

    def test_rising_revenue_not_penalised(self):
        fundamentals = {"revenue_growth_4q": [5, 7, 8, 10]}
        penalty = score_soft_penalties("TEST", fundamentals)
        assert penalty == 0.0


# ── Quality score and status tests ───────────────────────────────────────────

class TestQualityScore:
    def test_no_veto_no_penalty_max_score(self):
        ff = FilingFlags(severity="clear", flags=[])
        score = compute_quality_score([], 0.0, ff)
        assert score == 100

    def test_hard_veto_forces_zero(self):
        ff = FilingFlags(severity="clear", flags=[])
        score = compute_quality_score(["ASM/GSM listed"], 0.0, ff)
        assert score == 0

    def test_filing_block_forces_zero(self):
        ff = FilingFlags(severity="block", flags=[])
        score = compute_quality_score([], 0.0, ff)
        assert score == 0

    def test_filing_caution_deducts_20(self):
        ff = FilingFlags(severity="caution", flags=[])
        score = compute_quality_score([], 0.0, ff)
        assert score == 80

    def test_penalty_deducts_points(self):
        ff = FilingFlags(severity="clear", flags=[])
        score = compute_quality_score([], -3.0, ff)
        assert score == 70  # 100 - 30

    def test_combined_penalty_and_caution(self):
        ff = FilingFlags(severity="caution", flags=[])
        score = compute_quality_score([], -2.0, ff)
        assert score == 60  # 100 - 20 - 20

    def test_score_floored_at_zero(self):
        ff = FilingFlags(severity="caution", flags=[])
        score = compute_quality_score([], -8.0, ff)
        assert score == 0


class TestQualityStatus:
    def test_score_75_is_pass(self):
        assert quality_status(75) == "Pass"

    def test_score_70_is_pass(self):
        assert quality_status(70) == "Pass"

    def test_score_55_is_caution(self):
        assert quality_status(55) == "Caution"

    def test_score_40_is_caution(self):
        assert quality_status(40) == "Caution"

    def test_score_35_is_block(self):
        assert quality_status(35) == "Block"

    def test_score_0_is_block(self):
        assert quality_status(0) == "Block"

    def test_hard_veto_flag_forces_block(self):
        assert quality_status(80, has_hard_veto=True) == "Block"


# ── Filings monitor tests ─────────────────────────────────────────────────────

class TestFilingsMonitor:
    def test_sebi_action_last_7_days_is_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            ann_dir = _write_tagged_jsonl(Path(tmp), "SEBITEST", ["regulatory_action"], days_ago=3)
            ff = check_filings("SEBITEST", str(ann_dir), TODAY)
            assert ff.severity == "block"
            assert len(ff.flags) > 0

    def test_old_announcement_beyond_30_days_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            ann_dir = _write_tagged_jsonl(Path(tmp), "OLDNEWS", ["regulatory_action"], days_ago=35)
            ff = check_filings("OLDNEWS", str(ann_dir), TODAY)
            assert ff.severity == "clear"
            assert len(ff.flags) == 0

    def test_results_announcement_last_7_days_is_caution(self):
        with tempfile.TemporaryDirectory() as tmp:
            ann_dir = _write_tagged_jsonl(Path(tmp), "RESULTSCO", ["results"], days_ago=5)
            ff = check_filings("RESULTSCO", str(ann_dir), TODAY)
            assert ff.severity in ("caution", "block")

    def test_different_symbol_not_matched(self):
        with tempfile.TemporaryDirectory() as tmp:
            ann_dir = _write_tagged_jsonl(Path(tmp), "OTHERCO", ["regulatory_action"], days_ago=3)
            ff = check_filings("DIFFERENTCO", str(ann_dir), TODAY)
            assert ff.severity == "clear"

    def test_empty_cache_dir_returns_clear(self):
        with tempfile.TemporaryDirectory() as tmp:
            ff = check_filings("ANYCO", tmp, TODAY)
            assert ff.severity == "clear"
            assert ff.flags == []

    def test_flags_sorted_date_descending(self):
        with tempfile.TemporaryDirectory() as tmp:
            ann_dir = _write_tagged_jsonl(Path(tmp), "MULTI", ["results"], days_ago=5)
            _write_tagged_jsonl(Path(tmp), "MULTI", ["rating_change"], days_ago=15)
            ff = check_filings("MULTI", str(ann_dir), TODAY)
            if len(ff.flags) >= 2:
                assert ff.flags[0]["date"] >= ff.flags[1]["date"]


# ── Integration test: run_quality_gate ───────────────────────────────────────

class TestRunQualityGate:
    def test_full_pipeline_returns_all_candidates(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "state" / f"{TODAY}.json"
            results = run_quality_gate(
                candidates=["RELIANCE", "INFY", "TCS"],
                data_dir=tmp,
                state_path=str(state_path),
                today=TODAY,
            )
            assert len(results) == 3
            symbols = {r["symbol"] for r in results}
            assert symbols == {"RELIANCE", "INFY", "TCS"}

    def test_results_persisted_to_state_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "state" / f"{TODAY}.json"
            run_quality_gate(
                candidates=["RELIANCE"],
                data_dir=tmp,
                state_path=str(state_path),
                today=TODAY,
            )
            assert state_path.exists()
            with open(state_path, encoding="utf-8") as fh:
                state = json.load(fh)
            assert "quality_gate" in state
            assert len(state["quality_gate"]["results"]) == 1
            assert state["quality_gate"]["results"][0]["symbol"] == "RELIANCE"

    def test_asm_listed_candidate_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Inject ASM CSV
            ban_dir = Path(tmp) / "ban_asm_gsm"
            ban_dir.mkdir()
            with open(ban_dir / "asm.csv", "w") as fh:
                fh.write("Symbol\nFRAUDCO\n")
            state_path = Path(tmp) / "state" / f"{TODAY}.json"
            results = run_quality_gate(
                candidates=["FRAUDCO"],
                data_dir=tmp,
                state_path=str(state_path),
                today=TODAY,
            )
            assert results[0]["quality_status"] == "Block"
            assert results[0]["quality_score"] == 0
            assert len(results[0]["veto_reasons"]) > 0

    def test_all_result_dicts_have_required_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "state" / f"{TODAY}.json"
            results = run_quality_gate(
                candidates=["RELIANCE", "INFY"],
                data_dir=tmp,
                state_path=str(state_path),
                today=TODAY,
            )
            required_keys = {
                "symbol", "quality_score", "quality_status",
                "veto_reasons", "penalty_score", "penalty_details",
                "filing_severity", "filing_flags",
            }
            for r in results:
                assert required_keys.issubset(r.keys()), f"Missing keys in {r['symbol']}: {required_keys - r.keys()}"

    def test_good_fundamentals_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "state" / f"{TODAY}.json"
            fundamentals_map = {
                "TATA": {
                    "roe": 25, "roce": 22, "interest_coverage": 15.0,
                    "ocf_to_pat": 1.3, "promoter_pledge_pct": 2,
                    "revenue_growth_4q": [10, 12, 11, 13],
                    "pat_growth_4q": [12, 14, 13, 15],
                    "ebitda_margin_4q": [22, 23, 23, 24],
                }
            }
            results = run_quality_gate(
                candidates=["TATA"],
                data_dir=tmp,
                state_path=str(state_path),
                today=TODAY,
                fundamentals_map=fundamentals_map,
            )
            assert results[0]["quality_status"] == "Pass"
            assert results[0]["quality_score"] >= 70

    def test_bad_fundamentals_caution_or_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "state" / f"{TODAY}.json"
            fundamentals_map = {
                "BADCO": {
                    "roe": 2, "roce": 1, "interest_coverage": 0.8,
                    "ocf_to_pat": 0.2, "promoter_pledge_pct": 60,
                    "revenue_growth_4q": [-5, -6, -7, -8],
                    "pat_growth_4q": [-10, -12, -15, -18],
                    "ebitda_margin_4q": [15, 13, 10, 7],
                    "promoter_stake_change_4q": -6,
                    "fii_mf_holding_change_4q": -6,
                }
            }
            results = run_quality_gate(
                candidates=["BADCO"],
                data_dir=tmp,
                state_path=str(state_path),
                today=TODAY,
                fundamentals_map=fundamentals_map,
            )
            assert results[0]["quality_status"] in ("Caution", "Block")
            assert results[0]["quality_score"] < 70

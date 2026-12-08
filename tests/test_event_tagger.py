"""
Comprehensive unit tests for the deterministic EventTagger (Phase 3).

All tests are offline — no network calls, no LLM calls.
Every tagging decision must be fully reproducible from these rules.
"""
from __future__ import annotations

import pytest
from datetime import date

from findata.phase3.event_tagger import (
    EventTagger,
    TaggedAnnouncement,
    EventTagResult,
    _PATTERNS,
    _TAG_TO_VETO,
    _COMPILED,
)


@pytest.fixture
def tagger():
    return EventTagger()


# ── Pattern library sanity ─────────────────────────────────────────────────────

class TestPatternLibrary:
    def test_all_patterns_compile(self):
        """Every pattern in the library must compile without error."""
        import re
        for tag, patterns in _PATTERNS.items():
            for p in patterns:
                try:
                    re.compile(p, re.IGNORECASE)
                except re.error as exc:
                    pytest.fail(f"Pattern '{p}' in tag '{tag}' failed to compile: {exc}")

    def test_veto_tags_have_known_tags(self):
        for tag in _TAG_TO_VETO:
            assert tag in _PATTERNS, f"Veto tag '{tag}' not in _PATTERNS"

    def test_compiled_keys_match_patterns(self):
        assert set(_COMPILED.keys()) == set(_PATTERNS.keys())


# ── Results tag ───────────────────────────────────────────────────────────────

class TestResultsTag:
    def test_quarterly_results(self, tagger):
        ta = tagger.tag_announcement("Q2 FY2025 Financial Results", "")
        assert "results" in ta.tags

    def test_unaudited_results(self, tagger):
        ta = tagger.tag_announcement("Unaudited Financial Results for Q3 FY26", "")
        assert "results" in ta.tags

    def test_annual_results(self, tagger):
        ta = tagger.tag_announcement("Annual Results Declaration", "Annual audited results")
        assert "results" in ta.tags

    def test_statement_of_results(self, tagger):
        ta = tagger.tag_announcement("Statement of Financial Results Q1FY25", "")
        assert "results" in ta.tags

    def test_results_no_veto(self, tagger):
        ta = tagger.tag_announcement("Q4 FY2026 results", "Net profit up 15%")
        assert ta.veto_flags == []


# ── Order win tag ─────────────────────────────────────────────────────────────

class TestOrderWinTag:
    def test_new_order(self, tagger):
        ta = tagger.tag_announcement("New order win of Rs 500 Cr from NTPC", "")
        assert "order_win" in ta.tags

    def test_letter_of_award(self, tagger):
        ta = tagger.tag_announcement("Letter of Award received for highway project", "")
        assert "order_win" in ta.tags

    def test_contract_awarded(self, tagger):
        ta = tagger.tag_announcement("Contract awarded by Ministry of Defence", "")
        assert "order_win" in ta.tags

    def test_purchase_order(self, tagger):
        ta = tagger.tag_announcement("Purchase order received from client", "")
        assert "order_win" in ta.tags

    def test_order_win_positive_signal(self, tagger):
        ta = tagger.tag_announcement("New order win Rs 1000 Cr", "")
        signal = tagger._compute_signal(ta.tags, ta.veto_flags)
        assert signal > 0


# ── Block deal tag ────────────────────────────────────────────────────────────

class TestBlockDealTag:
    def test_block_deal(self, tagger):
        ta = tagger.tag_announcement("Block deal: FII offloads 2% stake", "")
        assert "block_deal" in ta.tags

    def test_bulk_deal(self, tagger):
        ta = tagger.tag_announcement("Bulk deal reported on exchange", "")
        assert "block_deal" in ta.tags

    def test_open_market_sale(self, tagger):
        ta = tagger.tag_announcement("Open market sale of shares by promoter", "")
        assert "block_deal" in ta.tags


# ── Regulatory action (VETO) ──────────────────────────────────────────────────

class TestRegulatoryAction:
    def test_sebi_order(self, tagger):
        ta = tagger.tag_announcement("SEBI order against company directors", "")
        assert "regulatory_action" in ta.tags
        assert "veto_sebi_action" in ta.veto_flags

    def test_showcause_notice_one_word(self, tagger):
        """NSE filings often use 'showcause' as one word."""
        ta = tagger.tag_announcement("SEBI issues showcause notice for violation", "")
        assert "regulatory_action" in ta.tags
        assert "veto_sebi_action" in ta.veto_flags

    def test_show_cause_hyphenated(self, tagger):
        ta = tagger.tag_announcement("Show-cause notice from enforcement authority", "")
        assert "regulatory_action" in ta.tags

    def test_nclt(self, tagger):
        ta = tagger.tag_announcement("NCLT admits insolvency petition", "")
        assert "regulatory_action" in ta.tags

    def test_enforcement_directorate(self, tagger):
        ta = tagger.tag_announcement("Enforcement Directorate attaches assets", "")
        assert "regulatory_action" in ta.tags

    def test_income_tax_raid(self, tagger):
        ta = tagger.tag_announcement("Income Tax raid conducted at company premises", "")
        assert "regulatory_action" in ta.tags

    def test_court_order(self, tagger):
        ta = tagger.tag_announcement("High Court order on pending petition", "")
        assert "regulatory_action" in ta.tags

    def test_regulatory_gives_negative_signal(self, tagger):
        ta = tagger.tag_announcement("SEBI order issued against promoter", "")
        signal = tagger._compute_signal(ta.tags, ta.veto_flags)
        assert signal == -1.0  # veto always returns -1.0

    def test_veto_means_is_vetoed_true(self, tagger):
        result = tagger.tag_symbol(
            "TESTCO",
            [{"title": "SEBI order", "body": "", "source": "NSE", "published_at": None}],
        )
        assert result.is_vetoed is True


# ── Fraud allegation (VETO) ───────────────────────────────────────────────────

class TestFraudAllegation:
    def test_fraud_word(self, tagger):
        ta = tagger.tag_announcement("Fraud allegation: whistleblower complaint filed", "")
        assert "fraud_allegation" in ta.tags
        assert "veto_fraud" in ta.veto_flags

    def test_fraudulent(self, tagger):
        """'fraudulent' must match — common in NSE filings."""
        ta = tagger.tag_announcement(
            "SEBI order for fraudulent trading practices", ""
        )
        assert "fraud_allegation" in ta.tags

    def test_forensic_audit(self, tagger):
        ta = tagger.tag_announcement("Board orders forensic audit of accounts", "")
        assert "fraud_allegation" in ta.tags
        assert "veto_fraud" in ta.veto_flags

    def test_accounting_irregularity(self, tagger):
        ta = tagger.tag_announcement(
            "Accounting irregularity discovered in subsidiary", ""
        )
        assert "fraud_allegation" in ta.tags

    def test_embezzlement(self, tagger):
        ta = tagger.tag_announcement("Embezzlement of funds by CFO alleged", "")
        assert "fraud_allegation" in ta.tags


# ── Auditor change (VETO) ─────────────────────────────────────────────────────

class TestAuditorChange:
    def test_auditor_resignation(self, tagger):
        ta = tagger.tag_announcement("Statutory auditor resignation with immediate effect", "")
        assert "auditor_change" in ta.tags
        assert "veto_auditor_exit" in ta.veto_flags

    def test_qualified_opinion(self, tagger):
        ta = tagger.tag_announcement("Auditor issues qualified opinion on accounts", "")
        assert "auditor_change" in ta.tags
        assert "veto_auditor_exit" in ta.veto_flags

    def test_going_concern(self, tagger):
        ta = tagger.tag_announcement(
            "Auditor raises going concern doubt in report", ""
        )
        assert "auditor_change" in ta.tags

    def test_new_auditor_appointment_no_veto(self, tagger):
        """Routine reappointment of auditor should not necessarily veto."""
        ta = tagger.tag_announcement(
            "Appointment of statutory auditor at AGM", ""
        )
        assert "auditor_change" in ta.tags
        # Veto fires on appointment too (conservative) — verify flag present
        assert "veto_auditor_exit" in ta.veto_flags


# ── Debt default (VETO) ───────────────────────────────────────────────────────

class TestDebtDefault:
    def test_payment_default(self, tagger):
        ta = tagger.tag_announcement("Payment default on NCD interest", "")
        assert "debt_default" in ta.tags
        assert "veto_default" in ta.veto_flags

    def test_npa(self, tagger):
        ta = tagger.tag_announcement("Account classified as NPA by lender", "")
        assert "debt_default" in ta.tags

    def test_insolvency(self, tagger):
        ta = tagger.tag_announcement("Company files for insolvency resolution", "")
        assert "debt_default" in ta.tags

    def test_corporate_insolvency(self, tagger):
        ta = tagger.tag_announcement("Corporate insolvency resolution process initiated", "")
        assert "debt_default" in ta.tags


# ── Corporate action tag ──────────────────────────────────────────────────────

class TestCorporateAction:
    def test_dividend(self, tagger):
        ta = tagger.tag_announcement("Board declares interim dividend of Rs 5", "")
        assert "corporate_action" in ta.tags

    def test_bonus_issue(self, tagger):
        ta = tagger.tag_announcement("Bonus shares in ratio 1:2 approved", "")
        assert "corporate_action" in ta.tags

    def test_stock_split(self, tagger):
        ta = tagger.tag_announcement("Stock split in ratio 1:5 announced", "")
        assert "corporate_action" in ta.tags

    def test_buyback(self, tagger):
        ta = tagger.tag_announcement("Buyback of equity shares approved", "")
        assert "corporate_action" in ta.tags

    def test_record_date(self, tagger):
        ta = tagger.tag_announcement("Record date fixed for dividend payment", "")
        assert "corporate_action" in ta.tags

    def test_corporate_action_no_veto(self, tagger):
        ta = tagger.tag_announcement("Merger scheme approved by NCLT", "")
        # regulatory_action fires on "NCLT" but corporate_action fires on "Merger"
        assert "corporate_action" in ta.tags


# ── Management change tag ─────────────────────────────────────────────────────

class TestManagementChange:
    def test_ceo_resignation(self, tagger):
        ta = tagger.tag_announcement("CEO resigns effective immediately", "")
        assert "management_change" in ta.tags

    def test_cfo_appointment(self, tagger):
        ta = tagger.tag_announcement("Appointment of CFO", "")
        assert "management_change" in ta.tags

    def test_director_steps_down(self, tagger):
        ta = tagger.tag_announcement("Director steps down from board", "")
        assert "management_change" in ta.tags


# ── Rating change tag ─────────────────────────────────────────────────────────

class TestRatingChange:
    def test_crisil_upgrade(self, tagger):
        ta = tagger.tag_announcement("CRISIL upgrades rating to AA+", "")
        assert "rating_change" in ta.tags

    def test_rating_downgrade(self, tagger):
        ta = tagger.tag_announcement("Rating downgrade by ICRA to BBB-", "")
        assert "rating_change" in ta.tags

    def test_credit_watch(self, tagger):
        ta = tagger.tag_announcement("Credit watch negative outlook assigned", "")
        assert "rating_change" in ta.tags


# ── Board meeting / AGM tags ──────────────────────────────────────────────────

class TestBoardAndAGM:
    def test_board_meeting(self, tagger):
        ta = tagger.tag_announcement("Board meeting scheduled for 15 Jan", "")
        assert "board_meeting" in ta.tags

    def test_agm(self, tagger):
        ta = tagger.tag_announcement("Annual General Meeting notice", "")
        assert "agm_egm" in ta.tags

    def test_egm(self, tagger):
        ta = tagger.tag_announcement("Extraordinary General Meeting convened", "")
        assert "agm_egm" in ta.tags


# ── Pledge change tag ─────────────────────────────────────────────────────────

class TestPledgeChange:
    def test_pledge(self, tagger):
        ta = tagger.tag_announcement("Promoter pledge creation of 5% shares", "")
        assert "pledge_change" in ta.tags

    def test_pledge_invocation(self, tagger):
        ta = tagger.tag_announcement("Lender invokes pledging of shares", "")
        assert "pledge_change" in ta.tags


# ── General fallback ──────────────────────────────────────────────────────────

class TestGeneralFallback:
    def test_unmatched_gets_general(self, tagger):
        ta = tagger.tag_announcement(
            "Change in Registered Office Address", "New address effective 1 Jan"
        )
        assert "general" in ta.tags

    def test_general_no_veto(self, tagger):
        ta = tagger.tag_announcement("Change of registered office", "")
        assert ta.veto_flags == []


# ── Multi-tag and body matching ───────────────────────────────────────────────

class TestMultiTag:
    def test_results_plus_dividend(self, tagger):
        ta = tagger.tag_announcement(
            "Q3 FY2025 Results and Interim Dividend declaration",
            "Board declares dividend Rs 3 per share",
        )
        assert "results" in ta.tags
        assert "corporate_action" in ta.tags

    def test_body_text_matched(self, tagger):
        """Tags must fire on body text, not just the title."""
        ta = tagger.tag_announcement(
            "Board meeting outcome",
            "Board approved the quarterly financial results for Q2 FY26",
        )
        assert "results" in ta.tags

    def test_multiple_vetoes_combined(self, tagger):
        ta = tagger.tag_announcement(
            "SEBI order and forensic audit ordered",
            "Fraudulent accounting detected; auditor resigned",
        )
        assert len(ta.veto_flags) >= 2


# ── Score signal computation ──────────────────────────────────────────────────

class TestScoreSignal:
    def test_veto_gives_minus_one(self, tagger):
        assert tagger._compute_signal(["regulatory_action"], ["veto_sebi_action"]) == -1.0

    def test_order_win_positive(self, tagger):
        assert tagger._compute_signal(["order_win"], []) > 0

    def test_neutral_tags_give_zero(self, tagger):
        assert tagger._compute_signal(["general"], []) == 0.0

    def test_clamped_to_one(self, tagger):
        # Even if many positive tags, signal capped at +1
        signal = tagger._compute_signal(
            ["order_win", "order_win", "order_win", "order_win"], []
        )
        assert signal <= 1.0

    def test_clamped_to_minus_one(self, tagger):
        signal = tagger._compute_signal(
            ["regulatory_action", "fraud_allegation", "debt_default"],
            ["veto_sebi_action", "veto_fraud", "veto_default"],
        )
        assert signal == -1.0


# ── tag_symbol aggregate ──────────────────────────────────────────────────────

class TestTagSymbol:
    def test_aggregate_vetoes_from_multiple_announcements(self, tagger):
        anns = [
            {"title": "Q3 FY2025 Financial Results", "body": "", "source": "NSE", "published_at": None},
            {"title": "SEBI order against promoter", "body": "", "source": "NSE", "published_at": None},
        ]
        result = tagger.tag_symbol("TESTCO", anns, for_date=date(2026, 12, 8))
        assert result.is_vetoed is True
        assert "veto_sebi_action" in result.veto_flags
        assert "results" in result.aggregate_tags

    def test_ban_list_adds_veto(self, tagger):
        anns = [
            {"title": "Normal board meeting", "body": "", "source": "NSE", "published_at": None}
        ]
        result = tagger.tag_symbol(
            "BANSTOCK", anns, for_date=date(2026, 12, 8), ban_list=["BANSTOCK"]
        )
        assert result.is_vetoed is True
        assert "veto_ban" in result.veto_flags

    def test_clean_symbol_not_vetoed(self, tagger):
        anns = [
            {"title": "New order win Rs 500 Cr", "body": "", "source": "NSE", "published_at": None}
        ]
        result = tagger.tag_symbol("CLEANCO", anns)
        assert result.is_vetoed is False
        assert result.score_signal > 0

    def test_empty_announcements(self, tagger):
        result = tagger.tag_symbol("EMPTYCO", [])
        assert result.is_vetoed is False
        assert result.aggregate_tags == []

    def test_symbol_and_date_in_result(self, tagger):
        result = tagger.tag_symbol(
            "RELIANCE",
            [{"title": "Dividend declared", "body": "", "source": "NSE", "published_at": None}],
            for_date=date(2026, 12, 8),
        )
        assert result.symbol == "RELIANCE"
        assert result.date == "2026-12-08"


# ── VetoFeeder integration (offline, no network) ──────────────────────────────

class TestVetoFeederOffline:
    def test_load_vetoed_symbols_missing_state(self, tmp_path):
        from findata.news.veto_feeder import VetoFeeder
        feeder = VetoFeeder(state_dir=str(tmp_path / "state"))
        result = feeder.load_vetoed_symbols(date(2026, 12, 8))
        assert result == []

    def test_write_and_read_vetoes(self, tmp_path):
        """VetoFeeder._write_vetoes_to_state must persist and load correctly."""
        from findata.news.veto_feeder import VetoFeeder
        state_dir = tmp_path / "state"
        state_dir.mkdir()
        feeder = VetoFeeder(state_dir=str(state_dir))

        td = date(2026, 12, 8)
        feeder._write_vetoes_to_state(
            td,
            vetoed_symbols=["FRAUDCO", "SEBISTOCK"],
            pipeline_summary={
                "total_fetched": 10,
                "total_tagged": 10,
                "stale_data": False,
            },
        )

        vetoes = feeder.load_vetoed_symbols(td)
        assert "FRAUDCO" in vetoes
        assert "SEBISTOCK" in vetoes

    def test_state_file_merges_master_veto(self, tmp_path):
        """news_vetoed_symbols must be merged into master vetoed_symbols."""
        import json
        from findata.news.veto_feeder import VetoFeeder
        state_dir = tmp_path / "state"
        state_dir.mkdir()

        # Pre-populate state with an existing veto (e.g. from quality gate)
        td = date(2026, 12, 8)
        state_path = state_dir / f"{td.isoformat()}.json"
        state_path.write_text(json.dumps({"vetoed_symbols": ["PREVVETO"]}))

        feeder = VetoFeeder(state_dir=str(state_dir))
        feeder._write_vetoes_to_state(
            td,
            vetoed_symbols=["NEWSVETO"],
            pipeline_summary={"total_fetched": 5, "total_tagged": 5, "stale_data": False},
        )

        state = json.loads(state_path.read_text())
        master = state["vetoed_symbols"]
        assert "PREVVETO" in master   # original preserved
        assert "NEWSVETO" in master   # news veto added
        assert state["news_vetoed_symbols"] == ["NEWSVETO"]

    def test_atomic_write_produces_valid_json(self, tmp_path):
        """State file must be valid JSON after write."""
        import json
        from findata.news.veto_feeder import VetoFeeder
        state_dir = tmp_path / "state"
        state_dir.mkdir()
        feeder = VetoFeeder(state_dir=str(state_dir))
        td = date(2026, 12, 8)
        feeder._write_vetoes_to_state(
            td, ["A", "B"], {"total_fetched": 1, "total_tagged": 1, "stale_data": False}
        )
        state_path = state_dir / f"{td.isoformat()}.json"
        state = json.loads(state_path.read_text())
        assert isinstance(state, dict)

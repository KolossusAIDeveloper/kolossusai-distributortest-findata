"""Phase 3 unit tests — event tagger, LLM summarizer (offline), US/Global mapper."""

import pytest
from datetime import date

from findata.phase3.event_tagger import EventTagger, EventTagResult
from findata.phase3.llm_summarizer import LLMSummarizer, _template_summary, _filing_hash
from findata.phase3.us_global_mapper import USGlobalMapper, SECTOR_MAP, STOCK_SECTOR_STATIC
from findata.phase3.pipeline import phase3_pipeline
from findata.scoring import score_stock


# ---------------------------------------------------------------------------
# Event Tagger
# ---------------------------------------------------------------------------

class TestEventTagger:
    def setup_method(self):
        self.tagger = EventTagger()

    def test_results_tag(self):
        ta = self.tagger.tag_announcement(
            "Q2 FY2025 Financial Results", "Unaudited results for Q2"
        )
        assert "results" in ta.tags

    def test_order_win_tag(self):
        ta = self.tagger.tag_announcement(
            "New order win of Rs 500 Cr", "Letter of award received"
        )
        assert "order_win" in ta.tags

    def test_regulatory_veto(self):
        ta = self.tagger.tag_announcement(
            "SEBI Order against company", "Adjudication order passed by SEBI"
        )
        assert "regulatory_action" in ta.tags
        assert "veto_sebi_action" in ta.veto_flags

    def test_fraud_veto(self):
        ta = self.tagger.tag_announcement(
            "Forensic audit ordered by board", ""
        )
        assert "fraud_allegation" in ta.tags
        assert "veto_fraud" in ta.veto_flags

    def test_auditor_exit_veto(self):
        ta = self.tagger.tag_announcement(
            "Statutory auditor resignation", "Auditor resigns citing disagreement"
        )
        assert "auditor_change" in ta.tags
        assert "veto_auditor_exit" in ta.veto_flags

    def test_debt_default_veto(self):
        ta = self.tagger.tag_announcement(
            "Payment default on NCDs", "Company has defaulted on payment"
        )
        assert "debt_default" in ta.tags
        assert "veto_default" in ta.veto_flags

    def test_corporate_action_tag(self):
        ta = self.tagger.tag_announcement(
            "Board declares dividend", "Rs 2 per share dividend announced"
        )
        assert "corporate_action" in ta.tags

    def test_management_change_tag(self):
        ta = self.tagger.tag_announcement(
            "CEO resigns effective December", "Change in key managerial personnel"
        )
        assert "management_change" in ta.tags

    def test_general_fallback(self):
        ta = self.tagger.tag_announcement(
            "Miscellaneous update from company", ""
        )
        assert "general" in ta.tags

    def test_symbol_vetoed_on_bad_announcement(self):
        result = self.tagger.tag_symbol(
            symbol="TESTCO",
            announcements=[
                {"title": "SEBI Order", "body": "SEBI adjudication order", "source": "NSE", "published_at": None}
            ],
            for_date=date(2025, 10, 1),
        )
        assert result.is_vetoed is True
        assert result.score_signal == -1.0

    def test_ban_list_veto(self):
        result = self.tagger.tag_symbol(
            symbol="BANNED",
            announcements=[],
            for_date=date(2025, 10, 1),
            ban_list=["BANNED", "OTHER"],
        )
        assert result.is_vetoed is True
        assert "veto_ban" in result.veto_flags

    def test_positive_signal_order_win(self):
        result = self.tagger.tag_symbol(
            symbol="GOODCO",
            announcements=[
                {"title": "Order Win of Rs 1000 Cr", "body": "Letter of award received", "source": "NSE", "published_at": None}
            ],
            for_date=date(2025, 10, 1),
        )
        assert result.is_vetoed is False
        assert result.score_signal > 0

    def test_no_announcements_zero_signal(self):
        result = self.tagger.tag_symbol(
            symbol="QUIET",
            announcements=[],
            for_date=date(2025, 10, 1),
        )
        assert result.is_vetoed is False
        assert result.score_signal == 0.0

    def test_multiple_tags_on_one_announcement(self):
        ta = self.tagger.tag_announcement(
            "Board meeting to consider Q2 results and dividend",
            "Board meeting notice for quarterly results"
        )
        assert "board_meeting" in ta.tags or "results" in ta.tags or "corporate_action" in ta.tags


# ---------------------------------------------------------------------------
# LLM Summarizer (offline — no API key)
# ---------------------------------------------------------------------------

class TestLLMSummarizer:
    def setup_method(self):
        self.s = LLMSummarizer()  # no API key in test env

    def test_template_fallback(self):
        result = self.s.summarize("Annual Results", "Revenue grew 20%", ["results"])
        assert len(result.summary) > 10
        assert result.llm_used is False

    def test_cache_hit(self):
        cache: dict = {}
        r1 = self.s.summarize("Title A", "Body A", ["results"], cache=cache)
        r2 = self.s.summarize("Title A", "Body A", ["results"], cache=cache)
        assert r2.cached is True
        assert r1.summary == r2.summary

    def test_cache_miss_different_body(self):
        cache: dict = {}
        r1 = self.s.summarize("Title A", "Body A", ["results"], cache=cache)
        r2 = self.s.summarize("Title A", "Body B", ["results"], cache=cache)
        assert r2.cached is False

    def test_filing_hash_deterministic(self):
        h1 = _filing_hash("T", "B")
        h2 = _filing_hash("T", "B")
        assert h1 == h2

    def test_filing_hash_unique(self):
        h1 = _filing_hash("T", "B1")
        h2 = _filing_hash("T", "B2")
        assert h1 != h2

    def test_template_contains_tag(self):
        s = _template_summary("Title", "Body text", ["order_win"])
        assert "order_win" in s

    def test_batch_summarize(self):
        filings = [
            {"title": "Results", "body": "Q2 profit up", "tags": ["results"]},
            {"title": "Order Win", "body": "Rs 200 Cr order", "tags": ["order_win"]},
        ]
        results = self.s.summarize_batch(filings)
        assert len(results) == 2
        assert all(len(r.summary) > 5 for r in results)


# ---------------------------------------------------------------------------
# US/Global Mapper
# ---------------------------------------------------------------------------

class TestUSGlobalMapper:
    def setup_method(self):
        self.mapper = USGlobalMapper()
        self.mock_feed = USGlobalMapper.mock_feed_data()

    def test_it_sector_positive_on_nasdaq_up(self):
        score = self.mapper.compute_sector_score("IT", self.mock_feed)
        assert score.score > 0   # mock has Nasdaq +1.2%, ADRs positive

    def test_aviation_negative_on_crude_up(self):
        feed = {"us_markets": {"CRUDE_WTI": {"pct_change": +3.0, "close": 90, "prev_close": 87}}, "asia_markets": {}}
        score = self.mapper.compute_sector_score("AVIATION", feed)
        assert score.score < 0   # crude up → aviation negative

    def test_energy_positive_on_crude_up(self):
        feed = {"us_markets": {"CRUDE_WTI": {"pct_change": +2.0, "close": 90, "prev_close": 88}}, "asia_markets": {}}
        score = self.mapper.compute_sector_score("ENERGY", feed)
        assert score.score > 0

    def test_score_clamped(self):
        feed = {"us_markets": {"NASDAQ": {"pct_change": +100.0, "close": 200, "prev_close": 100}}, "asia_markets": {}}
        score = self.mapper.compute_sector_score("IT", feed)
        assert -1.0 <= score.score <= 1.0

    def test_unknown_sector_zero(self):
        score = self.mapper.compute_sector_score("UNKNOWN_SECTOR", self.mock_feed)
        assert score.score == 0.0
        assert score.signals_used == 0

    def test_reliance_resolved_to_energy(self):
        result = self.mapper.score_stock("RELIANCE", self.mock_feed)
        assert result.stock_sector == "ENERGY"

    def test_tcs_resolved_to_it(self):
        result = self.mapper.score_stock("TCS", self.mock_feed)
        assert result.stock_sector == "IT"

    def test_sector_hint_overrides_static(self):
        result = self.mapper.score_stock("RELIANCE", self.mock_feed, sector_hint="pharma")
        assert result.stock_sector == "PHARMA"

    def test_all_sectors_computed(self):
        result = self.mapper.score_stock("RELIANCE", self.mock_feed)
        assert len(result.sector_scores) == len(SECTOR_MAP)

    def test_no_feed_data_unavailable(self):
        result = self.mapper.score_stock("RELIANCE", {"us_markets": {}, "asia_markets": {}})
        assert result.data_status == "unavailable"

    def test_data_status_fresh(self):
        result = self.mapper.score_stock("RELIANCE", self.mock_feed)
        assert result.data_status == "fresh"

    def test_signals_used_count(self):
        score = self.mapper.compute_sector_score("IT", self.mock_feed)
        assert score.signals_used > 0
        assert score.signals_used <= score.signals_available


# ---------------------------------------------------------------------------
# Phase 3 Pipeline
# ---------------------------------------------------------------------------

class TestPhase3Pipeline:
    def test_basic_run_no_announcements(self):
        result = phase3_pipeline(
            symbol="RELIANCE",
            for_date=date(2025, 10, 1),
            announcements=[],
        )
        assert result["symbol"] == "RELIANCE"
        assert "news_events" in result
        assert "us_global" in result
        assert "composite_inputs" in result

    def test_veto_propagates(self):
        result = phase3_pipeline(
            symbol="VETOSTOCK",
            for_date=date(2025, 10, 1),
            announcements=[
                {"title": "SEBI Order", "body": "adjudication order", "source": "NSE", "published_at": None}
            ],
        )
        assert result["news_events"]["is_vetoed"] is True
        assert result["news_events"]["score"] is None
        assert result["composite_inputs"]["news_events_score"] is None

    def test_us_global_score_present(self):
        result = phase3_pipeline(
            symbol="TCS",
            for_date=date(2025, 10, 1),
            announcements=[],
        )
        assert result["us_global"]["score"] is not None
        assert result["us_global"]["sector"] == "IT"

    def test_sector_heatmap_all_sectors(self):
        result = phase3_pipeline("RELIANCE", date(2025, 10, 1), [])
        assert len(result["us_global"]["sector_scores"]) == len(SECTOR_MAP)

    def test_pipeline_with_ban_list(self):
        result = phase3_pipeline(
            symbol="BANNED",
            for_date=date(2025, 10, 1),
            announcements=[],
            ban_list=["BANNED"],
        )
        assert result["news_events"]["is_vetoed"] is True


# ---------------------------------------------------------------------------
# Full composite score (all 4 modules)
# ---------------------------------------------------------------------------

class TestFullComposite:
    def test_composite_includes_phase3(self):
        from findata.adapters.mock_adapter import MockAdapter as MockDataAdapter
        from datetime import date as d

        adapter = MockDataAdapter()
        today = d(2025, 10, 1)

        bhavcopy, _ = adapter.fetch_bhavcopy(today)
        fo, _ = adapter.fetch_fo_bhavcopy(today)
        ban_df, _ = adapter.fetch_ban_list(today)
        part_oi, _ = adapter.fetch_participant_oi(today)
        fii_dii, _ = adapter.fetch_fii_dii(today)

        import pandas as pd
        symbol = "RELIANCE"
        bh = bhavcopy[bhavcopy["symbol"] == symbol] if bhavcopy is not None and "symbol" in bhavcopy.columns else (bhavcopy.head(5) if bhavcopy is not None else pd.DataFrame())
        ban_list = list(ban_df["symbol"].values) if ban_df is not None and "symbol" in ban_df.columns else []

        data = {
            "bhavcopy_history": bh,
            "fo_bhavcopy": fo if fo is not None else pd.DataFrame(),
            "ban_list": ban_list,
            "participant_oi": part_oi if part_oi is not None else pd.DataFrame(),
            "fii_dii": fii_dii if fii_dii is not None else pd.DataFrame(),
            "announcements": [],
            "feed_data": USGlobalMapper.mock_feed_data(),
            "sector_hint": None,
            "for_date": today,
        }

        result = score_stock(symbol, data)
        assert "news_events" in result
        assert "us_global" in result
        assert result["composite"] is not None
        # With all 4 modules, effective weight should approach 1.0
        assert result["effective_weight"] > 0.4

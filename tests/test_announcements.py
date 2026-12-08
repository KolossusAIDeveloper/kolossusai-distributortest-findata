"""
Tests for the NSE/BSE announcements fetcher and pipeline — Phase 3 wiring.
All tests run offline (no network calls).
"""
from __future__ import annotations

import json
import tempfile
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# announcements_fetcher unit tests
# ---------------------------------------------------------------------------

class TestNormaliseNSE:
    def _call(self, item, for_date=None):
        from findata.feeds.announcements_fetcher import _normalise_nse
        return _normalise_nse(item, for_date or date(2026, 12, 8))

    def test_happy_path(self):
        item = {"symbol": "INFY", "desc": "Q2 Results", "attchmntText": "PAT grew 11%", "an_dt": "abc123"}
        rec = self._call(item)
        assert rec is not None
        assert rec["symbol"] == "INFY"
        assert rec["title"] == "Q2 Results"
        assert rec["source"] == "NSE"
        assert rec["stale_data"] is False
        assert len(rec["announcement_id"]) == 32  # md5 hex

    def test_symbol_uppercased(self):
        item = {"symbol": "reliance", "desc": "Board Meeting", "an_dt": "x"}
        rec = self._call(item)
        assert rec["symbol"] == "RELIANCE"

    def test_missing_fields_returns_something(self):
        rec = self._call({})
        assert rec is not None  # should not crash on empty dict

    def test_stable_id_same_input(self):
        item = {"symbol": "TCS", "desc": "Results", "an_dt": "1"}
        r1 = self._call(item)
        r2 = self._call(item)
        assert r1["announcement_id"] == r2["announcement_id"]

    def test_different_input_different_id(self):
        item1 = {"symbol": "TCS", "desc": "Results", "an_dt": "1"}
        item2 = {"symbol": "TCS", "desc": "Order Win", "an_dt": "2"}
        assert self._call(item1)["announcement_id"] != self._call(item2)["announcement_id"]


class TestNormaliseBSE:
    def _call(self, item, for_date=None):
        from findata.feeds.announcements_fetcher import _normalise_bse
        return _normalise_bse(item, for_date or date(2026, 12, 8))

    def test_happy_path(self):
        item = {"SCRIP_CD": "500209", "NEWSSUB": "Dividend declared", "NEWSID": "9999"}
        rec = self._call(item)
        assert rec is not None
        assert rec["source"] == "BSE"
        assert rec["title"] == "Dividend declared"
        assert rec["stale_data"] is False

    def test_missing_fields_returns_something(self):
        rec = self._call({})
        assert rec is not None


class TestLoadCache:
    def test_empty_file(self, tmp_path):
        from findata.feeds.announcements_fetcher import _load_cache
        p = tmp_path / "empty.jsonl"
        p.write_text("")
        assert _load_cache(p) == []

    def test_valid_jsonl(self, tmp_path):
        from findata.feeds.announcements_fetcher import _load_cache
        p = tmp_path / "data.jsonl"
        p.write_text(
            json.dumps({"announcement_id": "a1", "title": "foo"}) + "\n" +
            json.dumps({"announcement_id": "a2", "title": "bar"}) + "\n"
        )
        records = _load_cache(p)
        assert len(records) == 2
        assert records[0]["title"] == "foo"

    def test_corrupt_line_skipped(self, tmp_path):
        from findata.feeds.announcements_fetcher import _load_cache
        p = tmp_path / "data.jsonl"
        p.write_text(
            json.dumps({"announcement_id": "ok"}) + "\n" +
            "NOT JSON\n" +
            json.dumps({"announcement_id": "also_ok"}) + "\n"
        )
        records = _load_cache(p)
        assert len(records) == 2


class TestIsStale:
    def test_missing_meta_is_stale(self, tmp_path, monkeypatch):
        from findata.feeds import announcements_fetcher as af
        monkeypatch.setattr(af, "CACHE_DIR", tmp_path)
        assert af.is_stale(date(2026, 12, 8)) is True

    def test_fresh_meta_not_stale(self, tmp_path, monkeypatch):
        from findata.feeds import announcements_fetcher as af
        from datetime import datetime, timezone
        monkeypatch.setattr(af, "CACHE_DIR", tmp_path)
        meta = {"last_fetch_utc": datetime.now(timezone.utc).isoformat(), "date": "2026-12-08"}
        (tmp_path / "2026-12-08.meta.json").write_text(json.dumps(meta))
        assert af.is_stale(date(2026, 12, 8)) is False


# ---------------------------------------------------------------------------
# announcements_pipeline unit tests
# ---------------------------------------------------------------------------

class TestRunAnnouncementsPipeline:
    """Run the pipeline with mocked fetch so no network calls are made."""

    def _mock_records(self):
        return [
            {
                "announcement_id": "id1",
                "source": "NSE",
                "symbol": "INFY",
                "date": "2026-12-08",
                "title": "SEBI issues showcause notice for fraudulent trading",
                "body": "SEBI order against promoter",
                "fetched_utc": "2026-12-08T02:30:00+00:00",
                "stale_data": False,
            },
            {
                "announcement_id": "id2",
                "source": "NSE",
                "symbol": "TCS",
                "date": "2026-12-08",
                "title": "Q2 FY2026 Financial Results — PAT grew 12% YoY",
                "body": "Revenue Rs 60,000 Cr, PAT Rs 12,000 Cr",
                "fetched_utc": "2026-12-08T02:30:00+00:00",
                "stale_data": False,
            },
        ]

    def test_pipeline_tags_and_vetoes(self, tmp_path, monkeypatch):
        import findata.feeds.announcements_pipeline as pipeline_mod
        import findata.feeds.announcements_fetcher as fetcher_mod

        monkeypatch.setattr(fetcher_mod, "CACHE_DIR", tmp_path / "ann")
        monkeypatch.setattr(pipeline_mod, "CACHE_DIR", tmp_path / "ann")

        # Patch state dir
        state_dir = tmp_path / "state"
        state_dir.mkdir()
        import findata.feeds.announcements_pipeline as ap
        original_update = ap._update_state_file

        def mock_update(for_date, tagged_records, vetoed_symbols):
            # write to tmp state dir
            import fcntl, tempfile as _tp
            state_path = state_dir / f"{for_date.isoformat()}.json"
            state = {}
            if state_path.exists():
                state = json.loads(state_path.read_text())
            state["announcements"] = {
                "total_tagged": len(tagged_records),
                "vetoed_symbols": sorted(vetoed_symbols),
                "records": tagged_records,
            }
            state_path.write_text(json.dumps(state, indent=2, default=str))

        monkeypatch.setattr(ap, "_update_state_file", mock_update)

        with patch.object(fetcher_mod, "fetch_announcements", return_value=self._mock_records()):
            with patch.object(fetcher_mod, "is_stale", return_value=True):
                result = ap.run_announcements_pipeline(
                    for_date=date(2026, 12, 8),
                    force_refetch=True,
                )

        assert result["total_fetched"] == 2
        assert result["total_tagged"] == 2
        # INFY should be vetoed (SEBI + fraud)
        assert "INFY" in result["vetoed_symbols"]
        # TCS should NOT be vetoed
        assert "TCS" not in result["vetoed_symbols"]

        # Verify tagged JSONL was written
        tagged_path = tmp_path / "ann" / "2026-12-08_tagged.jsonl"
        assert tagged_path.exists()
        lines = [json.loads(l) for l in tagged_path.read_text().splitlines() if l.strip()]
        assert len(lines) == 2

        infy = next(r for r in lines if r["symbol"] == "INFY")
        assert infy["is_vetoed"] is True
        assert "results" in [r for r in lines if r["symbol"] == "TCS"][0]["tags"]

    def test_pipeline_score_signal_range(self, tmp_path, monkeypatch):
        import findata.feeds.announcements_pipeline as ap
        import findata.feeds.announcements_fetcher as fetcher_mod

        monkeypatch.setattr(fetcher_mod, "CACHE_DIR", tmp_path / "ann")
        monkeypatch.setattr(ap, "CACHE_DIR", tmp_path / "ann")
        monkeypatch.setattr(ap, "_update_state_file", lambda *a, **kw: None)

        records = [
            {
                "announcement_id": "x1", "source": "NSE", "symbol": "RELIANCE",
                "date": "2026-12-08",
                "title": "New order win — Rs 500 Cr contract awarded",
                "body": "", "fetched_utc": "2026-12-08T02:30:00+00:00", "stale_data": False,
            }
        ]
        with patch.object(fetcher_mod, "fetch_announcements", return_value=records):
            with patch.object(fetcher_mod, "is_stale", return_value=True):
                result = ap.run_announcements_pipeline(
                    for_date=date(2026, 12, 8), force_refetch=True,
                )

        assert result["total_tagged"] == 1
        tagged = result["tagged"][0]
        assert -1.0 <= tagged["score_signal"] <= 1.0


class TestLoadTagged:
    def test_returns_empty_when_no_cache(self, tmp_path, monkeypatch):
        import findata.feeds.announcements_pipeline as ap
        monkeypatch.setattr(ap, "CACHE_DIR", tmp_path)
        assert ap.load_tagged(date(2026, 12, 8)) == []

    def test_returns_records_from_cache(self, tmp_path, monkeypatch):
        import findata.feeds.announcements_pipeline as ap
        monkeypatch.setattr(ap, "CACHE_DIR", tmp_path)
        (tmp_path / "2026-12-08_tagged.jsonl").write_text(
            json.dumps({"symbol": "TCS", "tags": ["results"]}) + "\n"
        )
        records = ap.load_tagged(date(2026, 12, 8))
        assert len(records) == 1
        assert records[0]["symbol"] == "TCS"

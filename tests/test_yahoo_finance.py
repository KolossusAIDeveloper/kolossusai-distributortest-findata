"""
Tests for the Yahoo Finance feed module.
All tests run offline using mocked HTTP — no network calls.
"""
import json
import time
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest


def _make_chart_response(price: float, prev_close: float = None, change_pct: float = None):
    """Build a minimal Yahoo Finance chart API response."""
    if prev_close is None:
        prev_close = price * 0.99
    if change_pct is None:
        change_pct = round((price - prev_close) / prev_close * 100, 2) if prev_close else 0.0
    return {
        "chart": {
            "result": [{
                "meta": {
                    "regularMarketPrice": price,
                    "chartPreviousClose": prev_close,
                    "regularMarketChangePercent": change_pct,
                    "regularMarketVolume": 1000000,
                    "currency": "INR",
                }
            }],
            "error": None,
        }
    }


def _make_mock_response(price, prev_close=None, status_code=200):
    mock = MagicMock()
    mock.status_code = status_code
    mock.json.return_value = _make_chart_response(price, prev_close)
    return mock


class TestSymbolMaps:
    """Symbol maps are defined and consistent."""

    def test_all_symbols_non_empty(self):
        from findata.feeds.yahoo_finance import ALL_SYMBOLS
        assert len(ALL_SYMBOLS) >= 20

    def test_indian_indices_has_nifty(self):
        from findata.feeds.yahoo_finance import INDIAN_INDICES
        assert "NIFTY50" in INDIAN_INDICES
        assert "BANKNIFTY" in INDIAN_INDICES
        assert "SENSEX" in INDIAN_INDICES
        assert "INDIA_VIX" in INDIAN_INDICES

    def test_us_indices_has_sp500(self):
        from findata.feeds.yahoo_finance import US_INDICES
        assert "SP500" in US_INDICES
        assert "NASDAQ" in US_INDICES
        assert "VIX" in US_INDICES

    def test_commodities_has_crude_gold(self):
        from findata.feeds.yahoo_finance import COMMODITIES
        assert "CRUDE_WTI" in COMMODITIES
        assert "GOLD" in COMMODITIES

    def test_forex_has_usdinr(self):
        from findata.feeds.yahoo_finance import FOREX
        assert "USDINR" in FOREX

    def test_adrs_present(self):
        from findata.feeds.yahoo_finance import ADRS
        assert "INFY" in ADRS
        assert "HDB" in ADRS


class TestFetchOne:
    """_fetch_one parses chart API responses correctly."""

    def test_valid_price_returned(self):
        from findata.feeds.yahoo_finance import _fetch_one
        with patch("findata.feeds.yahoo_finance._SESSION") as mock_sess:
            mock_sess.get.return_value = _make_mock_response(24100.0, 24000.0)
            result = _fetch_one("^NSEI")
        assert result is not None
        assert result["price"] == pytest.approx(24100.0, abs=1)
        assert result["valid"] is True
        assert result["source"] == "yahoo_finance_api"

    def test_change_pct_computed(self):
        from findata.feeds.yahoo_finance import _fetch_one
        with patch("findata.feeds.yahoo_finance._SESSION") as mock_sess:
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = _make_chart_response(24240.0, 24000.0, 1.0)
            mock_sess.get.return_value = mock_resp
            result = _fetch_one("^NSEI")
        assert result is not None
        assert result["change_pct"] == pytest.approx(1.0, abs=0.05)

    def test_404_returns_none(self):
        from findata.feeds.yahoo_finance import _fetch_one
        with patch("findata.feeds.yahoo_finance._SESSION") as mock_sess:
            mock_resp = MagicMock()
            mock_resp.status_code = 404
            mock_sess.get.return_value = mock_resp
            result = _fetch_one("INVALID")
        assert result is None

    def test_zero_price_returns_none(self):
        from findata.feeds.yahoo_finance import _fetch_one
        with patch("findata.feeds.yahoo_finance._SESSION") as mock_sess:
            mock_sess.get.return_value = _make_mock_response(0.0)
            result = _fetch_one("^NSEI")
        assert result is None

    def test_network_exception_returns_none(self):
        from findata.feeds.yahoo_finance import _fetch_one
        with patch("findata.feeds.yahoo_finance._SESSION") as mock_sess:
            mock_sess.get.side_effect = Exception("network error")
            result = _fetch_one("^NSEI")
        assert result is None


class TestSnapshotStructure:
    """get_market_snapshot returns all required keys."""

    def _mock_fetch_batch(self, symbol_map):
        return {
            key: {"price": 100.0, "change": 1.0, "change_pct": 1.0,
                  "prev_close": 99.0, "volume": 1000, "source": "yahoo_finance_api",
                  "timestamp": "2026-12-09T05:00:00+00:00", "stale": False, "valid": True}
            for key in symbol_map
        }

    def test_snapshot_has_required_keys(self):
        from findata.feeds.yahoo_finance import get_market_snapshot, clear_cache
        clear_cache()
        with patch("findata.feeds.yahoo_finance._fetch_batch", side_effect=self._mock_fetch_batch):
            snap = get_market_snapshot(force_refresh=True)
        assert "indian_indices" in snap
        assert "us_indices" in snap
        assert "commodities" in snap
        assert "forex" in snap
        assert "adrs" in snap
        assert "sector_etfs" in snap
        assert "last_updated" in snap
        assert "data_status" in snap
        assert snap["source"] == "yahoo_finance_api"
        assert snap["dhan_status"] == "disabled_pending_credentials"

    def test_nifty_banknifty_present(self):
        from findata.feeds.yahoo_finance import get_market_snapshot, clear_cache
        clear_cache()
        with patch("findata.feeds.yahoo_finance._fetch_batch", side_effect=self._mock_fetch_batch):
            snap = get_market_snapshot(force_refresh=True)
        assert "NIFTY50" in snap["indian_indices"]
        assert "BANKNIFTY" in snap["indian_indices"]


class TestCache:
    """Cache read/write round-trips."""

    def test_clear_cache_removes_memory(self, tmp_path, monkeypatch):
        import findata.feeds.yahoo_finance as yf_mod
        monkeypatch.setattr(yf_mod, "_CACHE_FILE", tmp_path / "snapshot.json")
        monkeypatch.setattr(yf_mod, "_memory_cache", {"test": "data"})
        monkeypatch.setattr(yf_mod, "_memory_cache_ts", time.time())
        yf_mod.clear_cache()
        assert yf_mod._memory_cache == {}
        assert yf_mod._memory_cache_ts == 0.0

    def test_save_and_load_cache(self, tmp_path, monkeypatch):
        import findata.feeds.yahoo_finance as yf_mod
        monkeypatch.setattr(yf_mod, "_CACHE_FILE", tmp_path / "snapshot.json")
        monkeypatch.setattr(yf_mod, "_CACHE_DIR", tmp_path)
        data = {"data_status": "fresh", "source": "yahoo_finance_api", "test": 123}
        yf_mod._save_cache(data)
        loaded = yf_mod._load_cache()
        assert loaded is not None
        assert loaded["test"] == 123


class TestConvenienceFunctions:
    """get_nifty_banknifty and get_vix return correct values."""

    @patch("findata.feeds.yahoo_finance.get_market_snapshot")
    def test_get_nifty_banknifty(self, mock_snap):
        from findata.feeds.yahoo_finance import get_nifty_banknifty
        mock_snap.return_value = {
            "indian_indices": {
                "NIFTY50": {"price": 24500.0, "valid": True},
                "BANKNIFTY": {"price": 52000.0, "valid": True},
            }
        }
        nifty, banknifty = get_nifty_banknifty()
        assert nifty == 24500.0
        assert banknifty == 52000.0

    @patch("findata.feeds.yahoo_finance.get_market_snapshot")
    def test_get_vix(self, mock_snap):
        from findata.feeds.yahoo_finance import get_vix
        mock_snap.return_value = {
            "indian_indices": {
                "INDIA_VIX": {"price": 14.5, "valid": True},
                "NIFTY50": {"price": 24500.0, "valid": True},
                "BANKNIFTY": {"price": 52000.0, "valid": True},
            }
        }
        vix = get_vix()
        assert vix == 14.5

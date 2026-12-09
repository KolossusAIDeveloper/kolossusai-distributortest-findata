"""
Tests for the Yahoo Finance feed module.
All tests run offline using mocked yfinance — no network calls.
"""
import json
import time
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest
import pandas as pd
import numpy as np


def _make_mock_download(tickers, prices=None):
    """Build a minimal yfinance.download() return value."""
    if prices is None:
        prices = {t: [100.0, 101.0] for t in tickers}

    dates = pd.date_range("2026-12-08", periods=2)
    if len(tickers) == 1:
        df = pd.DataFrame({"Close": prices[tickers[0]], "Volume": [1000000, 1200000]}, index=dates)
    else:
        close_data = {t: prices.get(t, [100.0, 101.0]) for t in tickers}
        df = pd.DataFrame(
            close_data,
            index=dates,
        )
        df.columns = pd.MultiIndex.from_tuples([("Close", t) for t in tickers])
        vol_data = {t: [1000000, 1200000] for t in tickers}
        vol_df = pd.DataFrame(vol_data, index=dates)
        vol_df.columns = pd.MultiIndex.from_tuples([("Volume", t) for t in tickers])
        df = pd.concat([df, vol_df], axis=1)
    return df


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


class TestFetchBatch:
    """_fetch_yfinance_batch parses results correctly."""

    @patch("yfinance.download")
    def test_valid_prices_returned(self, mock_dl):
        from findata.feeds.yahoo_finance import _fetch_yfinance_batch
        mock_dl.return_value = _make_mock_download(["^NSEI", "^NSEBANK"], {"^NSEI": [24000, 24100], "^NSEBANK": [51000, 51200]})
        result = _fetch_yfinance_batch(["^NSEI", "^NSEBANK"])
        assert "^NSEI" in result
        assert result["^NSEI"]["price"] == pytest.approx(24100.0, abs=1)
        assert result["^NSEI"]["valid"] is True
        assert result["^NSEI"]["source"] == "yahoo_finance"

    @patch("yfinance.download")
    def test_change_pct_computed(self, mock_dl):
        from findata.feeds.yahoo_finance import _fetch_yfinance_batch
        mock_dl.return_value = _make_mock_download(["^NSEI"], {"^NSEI": [24000, 24240]})
        result = _fetch_yfinance_batch(["^NSEI"])
        chg = result["^NSEI"]["change_pct"]
        assert chg == pytest.approx(1.0, abs=0.05)

    @patch("yfinance.download")
    def test_empty_df_returns_empty(self, mock_dl):
        from findata.feeds.yahoo_finance import _fetch_yfinance_batch
        mock_dl.return_value = pd.DataFrame()
        result = _fetch_yfinance_batch(["^NSEI"])
        assert result == {}

    @patch("yfinance.download", side_effect=Exception("network error"))
    def test_exception_returns_empty(self, mock_dl):
        from findata.feeds.yahoo_finance import _fetch_yfinance_batch
        result = _fetch_yfinance_batch(["^NSEI"])
        assert result == {}

    @patch("yfinance.download")
    def test_zero_price_marked_invalid(self, mock_dl):
        from findata.feeds.yahoo_finance import _fetch_yfinance_batch
        mock_dl.return_value = _make_mock_download(["^NSEI"], {"^NSEI": [0.0, 0.0]})
        result = _fetch_yfinance_batch(["^NSEI"])
        # Either absent or marked invalid
        if "^NSEI" in result:
            assert result["^NSEI"]["valid"] is False


class TestSnapshotStructure:
    """get_market_snapshot returns all required keys."""

    @patch("findata.feeds.yahoo_finance._fetch_yfinance_batch")
    @patch("findata.feeds.yahoo_finance._fetch_yfinance_single")
    def test_snapshot_has_required_keys(self, mock_single, mock_batch):
        from findata.feeds.yahoo_finance import get_market_snapshot, clear_cache, ALL_SYMBOLS
        clear_cache()
        # Return valid prices for all tickers
        mock_batch.return_value = {
            ticker: {"price": 100.0, "change": 1.0, "change_pct": 1.0,
                     "prev_close": 99.0, "volume": 1000, "source": "yahoo_finance",
                     "timestamp": "2026-12-09T05:00:00+00:00", "stale": False, "valid": True}
            for ticker in ALL_SYMBOLS.values()
        }
        mock_single.return_value = None
        snap = get_market_snapshot(force_refresh=True)

        assert "indian_indices" in snap
        assert "us_indices" in snap
        assert "commodities" in snap
        assert "forex" in snap
        assert "adrs" in snap
        assert "sector_etfs" in snap
        assert "last_updated" in snap
        assert "data_status" in snap
        assert snap["source"] == "yahoo_finance"
        assert snap["dhan_status"] == "disabled_pending_credentials"

    @patch("findata.feeds.yahoo_finance._fetch_yfinance_batch")
    @patch("findata.feeds.yahoo_finance._fetch_yfinance_single")
    def test_nifty_banknifty_present(self, mock_single, mock_batch):
        from findata.feeds.yahoo_finance import get_market_snapshot, clear_cache, ALL_SYMBOLS
        clear_cache()
        mock_batch.return_value = {
            ticker: {"price": 100.0, "change": 1.0, "change_pct": 1.0,
                     "prev_close": 99.0, "volume": 1000, "source": "yahoo_finance",
                     "timestamp": "2026-12-09T05:00:00+00:00", "stale": False, "valid": True}
            for ticker in ALL_SYMBOLS.values()
        }
        mock_single.return_value = None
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
        data = {"data_status": "fresh", "source": "yahoo_finance", "test": 123}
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

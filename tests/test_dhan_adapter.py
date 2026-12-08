"""
Tests for DhanBrokerAdapter and MockBrokerAdapter (Dhan coverage).

All tests run OFFLINE — no network calls, no credentials required.
DhanBrokerAdapter without credentials must return stale/invalid data gracefully.
"""
from __future__ import annotations

import os
from datetime import date, datetime, timezone
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from findata.broker.dhan_broker import DhanBrokerAdapter, _STATIC_SECURITY_IDS
from findata.broker.base_broker import Quote, PreOpenQuote


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def adapter_no_creds(monkeypatch):
    """DhanBrokerAdapter with no credentials — safe fallback mode."""
    monkeypatch.delenv("DHAN_CLIENT_ID", raising=False)
    monkeypatch.delenv("DHAN_ACCESS_TOKEN", raising=False)
    return DhanBrokerAdapter()


@pytest.fixture
def adapter_with_creds(monkeypatch):
    """DhanBrokerAdapter with fake credentials — for mocking API calls."""
    monkeypatch.setenv("DHAN_CLIENT_ID", "test_client_123")
    monkeypatch.setenv("DHAN_ACCESS_TOKEN", "test_token_abc")
    return DhanBrokerAdapter()


# ── No-credentials fallback tests ─────────────────────────────────────────────

class TestNoCreds:
    def test_name(self, adapter_no_creds):
        assert adapter_no_creds.name() == "DhanBrokerAdapter"

    def test_get_quote_returns_stale(self, adapter_no_creds):
        result = adapter_no_creds.get_quote(["RELIANCE", "INFY"])
        assert set(result.keys()) == {"RELIANCE", "INFY"}
        for sym, q in result.items():
            assert isinstance(q, Quote)
            assert q.stale is True
            assert q.ltp == 0.0
            assert q.source == "dhan"

    def test_get_preopen_returns_invalid(self, adapter_no_creds):
        result = adapter_no_creds.get_preopen_quotes(["TCS"])
        assert "TCS" in result
        pq = result["TCS"]
        assert isinstance(pq, PreOpenQuote)
        assert pq.valid is False
        assert pq.iep is None

    def test_get_intraday_candles_returns_none(self, adapter_no_creds):
        from_dt = datetime(2026, 12, 8, 9, 15, tzinfo=timezone.utc)
        to_dt = datetime(2026, 12, 8, 11, 0, tzinfo=timezone.utc)
        result = adapter_no_creds.get_intraday_candles("RELIANCE", 5, from_dt, to_dt)
        assert result is None

    def test_health_check_no_credentials(self, adapter_no_creds):
        health = adapter_no_creds.health_check()
        assert health["status"] == "no_credentials"
        assert "DHAN_CLIENT_ID" in health["note"]

    def test_is_market_open_returns_bool(self, adapter_no_creds):
        result = adapter_no_creds.is_market_open()
        assert isinstance(result, bool)


# ── Static security ID map ────────────────────────────────────────────────────

class TestSecurityIdMap:
    def test_reliance_in_static_map(self):
        assert "RELIANCE" in _STATIC_SECURITY_IDS
        assert _STATIC_SECURITY_IDS["RELIANCE"] == "2885"

    def test_all_ids_are_strings(self):
        for sym, sid in _STATIC_SECURITY_IDS.items():
            assert isinstance(sym, str) and sym
            assert isinstance(sid, str) and sid.isdigit(), f"{sym} has non-numeric sid: {sid}"

    def test_map_has_minimum_coverage(self):
        assert len(_STATIC_SECURITY_IDS) >= 20

    def test_get_security_id_known_symbol(self, adapter_no_creds):
        sid = adapter_no_creds._get_security_id("INFY")
        assert sid == _STATIC_SECURITY_IDS["INFY"]

    def test_get_security_id_unknown_symbol(self, adapter_no_creds):
        # Unknown symbol with instruments list load disabled
        adapter_no_creds._instruments_loaded = True  # skip network
        sid = adapter_no_creds._get_security_id("UNKNOWNSYMXYZ")
        assert sid is None


# ── API response parsing ───────────────────────────────────────────────────────

class TestOHLCVParsing:
    def test_parse_ohlcv_valid_response(self, adapter_no_creds):
        resp = {
            "open": [100.0, 101.0, 102.0],
            "high": [103.0, 104.0, 105.0],
            "low": [99.0, 100.0, 101.0],
            "close": [101.5, 102.5, 103.5],
            "volume": [10000, 20000, 15000],
            "start_Time": [1733638200, 1733638500, 1733638800],
        }
        df = adapter_no_creds._parse_ohlcv(resp)
        assert df is not None
        assert len(df) == 3
        assert list(df.columns) == ["datetime", "open", "high", "low", "close", "volume"]
        assert df["close"].iloc[0] == 101.5

    def test_parse_ohlcv_empty_response(self, adapter_no_creds):
        resp = {"open": [], "high": [], "low": [], "close": [], "volume": [], "start_Time": []}
        df = adapter_no_creds._parse_ohlcv(resp)
        assert df is None

    def test_parse_ohlcv_sorted_by_datetime(self, adapter_no_creds):
        resp = {
            "open": [100.0, 102.0],
            "high": [101.0, 103.0],
            "low": [99.0, 101.0],
            "close": [100.5, 102.5],
            "volume": [5000, 7000],
            "start_Time": [1733638800, 1733638200],  # reversed
        }
        df = adapter_no_creds._parse_ohlcv(resp)
        assert df is not None
        assert df["datetime"].iloc[0] < df["datetime"].iloc[1]

    def test_parse_ohlcv_malformed_returns_none(self, adapter_no_creds):
        df = adapter_no_creds._parse_ohlcv({"unexpected": "structure"})
        assert df is None


# ── Live API call mocking ──────────────────────────────────────────────────────

class TestLiveAPIMocked:
    def test_get_quote_parses_response(self, adapter_with_creds):
        mock_resp = {
            "data": {
                "NSE_EQ": {
                    "2885": {
                        "last_price": 2950.5,
                        "open_price": 2920.0,
                        "high_price": 2960.0,
                        "low_price": 2910.0,
                        "close_price": 2900.0,
                        "volume": 1234567,
                    }
                }
            }
        }
        with patch.object(adapter_with_creds, "_post", return_value=mock_resp):
            result = adapter_with_creds.get_quote(["RELIANCE"])
        assert "RELIANCE" in result
        q = result["RELIANCE"]
        assert q.ltp == 2950.5
        assert q.stale is False
        assert q.source == "dhan"

    def test_get_preopen_valid_iep(self, adapter_with_creds):
        mock_resp = {
            "data": {
                "NSE_EQ": {
                    "2885": {
                        "last_price": 2905.0,
                        "open_price": 2906.5,
                        "volume": 50000,
                        "buy_quantity": 30000,
                        "sell_quantity": 20000,
                    }
                }
            }
        }
        with patch.object(adapter_with_creds, "_post", return_value=mock_resp):
            result = adapter_with_creds.get_preopen_quotes(["RELIANCE"])
        assert "RELIANCE" in result
        pq = result["RELIANCE"]
        assert pq.valid is True
        assert pq.iep == 2906.5
        assert pq.total_buy_qty == 30000

    def test_get_quote_api_error_returns_stale(self, adapter_with_creds):
        with patch.object(adapter_with_creds, "_post", side_effect=Exception("timeout")):
            result = adapter_with_creds.get_quote(["RELIANCE"])
        assert "RELIANCE" in result
        assert result["RELIANCE"].stale is True

    def test_get_intraday_candles_calls_correct_endpoint(self, adapter_with_creds):
        mock_resp = {
            "open": [2900.0], "high": [2910.0], "low": [2895.0],
            "close": [2905.0], "volume": [10000],
            "start_Time": [1733638200],
        }
        from_dt = datetime(2026, 12, 8, 9, 30, tzinfo=timezone.utc)
        to_dt = datetime(2026, 12, 8, 10, 30, tzinfo=timezone.utc)
        with patch.object(adapter_with_creds, "_post", return_value=mock_resp) as mock_post:
            df = adapter_with_creds.get_intraday_candles("RELIANCE", 5, from_dt, to_dt)
        assert df is not None
        assert len(df) == 1
        # Verify correct endpoint was called
        call_args = mock_post.call_args
        assert "/v2/charts/intraday" in call_args[0][0]
        payload = call_args[0][1]
        assert payload["securityId"] == "2885"
        assert payload["interval"] == "5"

    def test_unsupported_interval_returns_none(self, adapter_with_creds):
        from_dt = datetime(2026, 12, 8, 9, 30, tzinfo=timezone.utc)
        to_dt = datetime(2026, 12, 8, 10, 30, tzinfo=timezone.utc)
        result = adapter_with_creds.get_intraday_candles("RELIANCE", 7, from_dt, to_dt)
        assert result is None


# ── Factory integration ────────────────────────────────────────────────────────

class TestFactory:
    def test_factory_returns_dhan_when_env_set(self, monkeypatch):
        monkeypatch.setenv("BROKER_ADAPTER", "dhan")
        monkeypatch.setenv("DHAN_CLIENT_ID", "x")
        monkeypatch.setenv("DHAN_ACCESS_TOKEN", "y")
        from findata.broker.base_broker import get_broker_adapter
        adapter = get_broker_adapter()
        assert adapter.name() == "DhanBrokerAdapter"

    def test_factory_defaults_to_mock(self, monkeypatch):
        monkeypatch.delenv("BROKER_ADAPTER", raising=False)
        from findata.broker.base_broker import get_broker_adapter
        adapter = get_broker_adapter()
        assert adapter.name() == "MockBrokerAdapter"

"""Tests for the nse-bse-api Python adapter (all offline — no network calls)."""
from __future__ import annotations

import json
import time
from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from findata.feeds.nse_bse_api import NseBseApiAdapter, _empty_result, NSE_TO_BSE_SCRIPCODE


# ── Helpers ───────────────────────────────────────────────────────────────────

def _mock_response(data, ok=True, status=200):
    resp = MagicMock()
    resp.status_code = status
    resp.json.return_value = {"ok": ok, "data": data, "ts": "2026-12-08T08:00:00Z"}
    resp.raise_for_status = MagicMock()
    return resp


# ── Instantiation ─────────────────────────────────────────────────────────────

def test_default_base_url():
    adapter = NseBseApiAdapter()
    assert "localhost" in adapter.base_url or "3100" in adapter.base_url


def test_custom_base_url():
    adapter = NseBseApiAdapter(base_url="http://custom-host:4000")
    assert adapter.base_url == "http://custom-host:4000"


def test_env_base_url(monkeypatch):
    monkeypatch.setenv("NSE_BSE_API_URL", "http://env-host:5000")
    adapter = NseBseApiAdapter()
    assert adapter.base_url == "http://env-host:5000"


# ── is_available ──────────────────────────────────────────────────────────────

def test_is_available_true():
    adapter = NseBseApiAdapter()
    with patch.object(adapter._session, "get", return_value=_mock_response({})):
        assert adapter.is_available() is True


def test_is_available_false_connection_error():
    import requests
    adapter = NseBseApiAdapter()
    with patch.object(adapter._session, "get", side_effect=requests.exceptions.ConnectionError):
        assert adapter.is_available() is False


def test_is_available_false_non_200():
    resp = _mock_response({}, status=500)
    resp.status_code = 500
    adapter = NseBseApiAdapter()
    with patch.object(adapter._session, "get", return_value=resp):
        # health endpoint returned 500 → unavailable
        assert adapter.is_available() is False


# ── _get / error paths ────────────────────────────────────────────────────────

def test_get_connection_error_returns_stale():
    import requests
    adapter = NseBseApiAdapter()
    with patch.object(adapter._session, "get", side_effect=requests.exceptions.ConnectionError):
        result = adapter._get("/nse/quote", {"symbol": "RELIANCE"})
    assert result["ok"] is False
    assert result["stale"] is True
    assert "not reachable" in result["error"]


def test_get_timeout_returns_stale():
    import requests
    adapter = NseBseApiAdapter()
    with patch.object(adapter._session, "get", side_effect=requests.exceptions.Timeout):
        result = adapter._get("/nse/quote", {"symbol": "RELIANCE"})
    assert result["ok"] is False
    assert "timeout" in result["error"].lower()


def test_get_success():
    adapter = NseBseApiAdapter()
    payload = {"lastPrice": 2800.0, "pChange": 0.5}
    with patch.object(adapter._session, "get", return_value=_mock_response(payload)):
        result = adapter._get("/nse/quote", {"symbol": "RELIANCE"})
    assert result["ok"] is True
    assert result["data"] == payload
    assert result["source"] == "nse_bse_api"


# ── get_quote ─────────────────────────────────────────────────────────────────

def test_get_quote_success():
    adapter = NseBseApiAdapter()
    payload = {"priceInfo": {"lastPrice": 2800.0, "pChange": 1.2}}
    with patch.object(adapter._session, "get", return_value=_mock_response(payload)):
        result = adapter.get_quote("RELIANCE")
    assert result["ok"] is True


def test_get_quote_uppercases_symbol():
    adapter = NseBseApiAdapter()
    captured = {}
    def fake__get(path, params=None, cache_ttl_s=0):
        captured["params"] = params
        return {"ok": True, "data": {}, "stale": False, "source": "nse_bse_api", "error": None}
    with patch.object(adapter, "_get", side_effect=fake__get):
        adapter.get_quote("reliance")
    assert captured["params"]["symbol"] == "RELIANCE"


# ── get_preopen ───────────────────────────────────────────────────────────────

def test_get_preopen_default_key():
    adapter = NseBseApiAdapter()
    captured = {}
    def fake__get(path, params=None, cache_ttl_s=0):
        captured["params"] = params
        return {"ok": True, "data": {"data": []}, "stale": False, "source": "nse_bse_api", "error": None}
    with patch.object(adapter, "_get", side_effect=fake__get):
        adapter.get_preopen()
    assert captured["params"]["key"] == "NIFTY"


def test_get_preopen_custom_key():
    adapter = NseBseApiAdapter()
    captured = {}
    def fake__get(path, params=None, cache_ttl_s=0):
        captured["params"] = params
        return {"ok": True, "data": {"data": []}, "stale": False, "source": "nse_bse_api", "error": None}
    with patch.object(adapter, "_get", side_effect=fake__get):
        adapter.get_preopen("BANKNIFTY")
    assert captured["params"]["key"] == "BANKNIFTY"


# ── get_historical ────────────────────────────────────────────────────────────

def test_get_historical_default_dates():
    adapter = NseBseApiAdapter()
    captured = {}
    def fake__get(path, params=None, cache_ttl_s=0):
        captured["params"] = params
        return {"ok": True, "data": [], "stale": False, "source": "nse_bse_api", "error": None}
    with patch.object(adapter, "_get", side_effect=fake__get):
        adapter.get_historical("TCS")
    assert "from" in captured["params"]
    assert "to" in captured["params"]
    assert captured["params"]["symbol"] == "TCS"


def test_get_historical_custom_dates():
    adapter = NseBseApiAdapter()
    captured = {}
    def fake__get(path, params=None, cache_ttl_s=0):
        captured["params"] = params
        return {"ok": True, "data": [], "stale": False, "source": "nse_bse_api", "error": None}
    with patch.object(adapter, "_get", side_effect=fake__get):
        adapter.get_historical("INFY", from_date=date(2026, 1, 1), to_date=date(2026, 1, 31))
    assert captured["params"]["from"] == "2026-01-01"
    assert captured["params"]["to"] == "2026-01-31"


# ── BSE scripcode map ─────────────────────────────────────────────────────────

def test_bse_scripcode_map_coverage():
    for sym in ["RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK"]:
        assert sym in NSE_TO_BSE_SCRIPCODE
        assert NSE_TO_BSE_SCRIPCODE[sym].isdigit()


def test_get_bse_quote_by_symbol_no_mapping():
    adapter = NseBseApiAdapter()
    result = adapter.get_bse_quote_by_symbol("UNKNOWNSYM")
    assert result["ok"] is False
    assert "No BSE scripcode" in result["error"]


def test_get_bse_quote_by_symbol_uses_scripcode():
    adapter = NseBseApiAdapter()
    captured = {}
    def fake__get(path, params=None, cache_ttl_s=0):
        captured["params"] = params
        return {"ok": True, "data": {"CurrRate": 2800.0}, "stale": False, "source": "nse_bse_api", "error": None}
    with patch.object(adapter, "_get", side_effect=fake__get):
        adapter.get_bse_quote_by_symbol("RELIANCE")
    assert captured["params"]["scripcode"] == NSE_TO_BSE_SCRIPCODE["RELIANCE"]


# ── Normalisation ─────────────────────────────────────────────────────────────

def test_normalise_nse_quote():
    raw = {"priceInfo": {"lastPrice": 2800.0, "pChange": 1.5, "totalTradedVolume": 1000000}}
    result = NseBseApiAdapter._normalise_nse_quote("RELIANCE", raw)
    assert result["ok"] is True
    assert result["data"]["last_price"] == 2800.0
    assert result["data"]["symbol"] == "RELIANCE"
    assert result["source"] == "nse_bse_api/nse"


def test_normalise_bse_quote():
    raw = {"CurrRate": 2795.0, "PerChange": 1.2, "High": 2810.0, "Low": 2780.0}
    result = NseBseApiAdapter._normalise_bse_quote("RELIANCE", raw)
    assert result["ok"] is True
    assert result["data"]["last_price"] == 2795.0
    assert result["source"] == "nse_bse_api/bse"


# ── get_best_quote fallback chain ─────────────────────────────────────────────

def test_get_best_quote_uses_nse_on_success():
    adapter = NseBseApiAdapter()
    nse_data = {"priceInfo": {"lastPrice": 2800.0}}
    with patch.object(adapter, "get_quote", return_value={"ok": True, "data": nse_data, "stale": False}):
        result = adapter.get_best_quote("RELIANCE")
    assert result["source"] == "nse_bse_api/nse"
    assert result["data"]["last_price"] == 2800.0


def test_get_best_quote_falls_back_to_bse():
    adapter = NseBseApiAdapter()
    bse_data = {"CurrRate": 2790.0}
    with patch.object(adapter, "get_quote", return_value={"ok": False, "data": None, "error": "fail"}):
        with patch.object(adapter, "get_bse_quote_by_symbol",
                          return_value={"ok": True, "data": bse_data, "stale": False}):
            result = adapter.get_best_quote("RELIANCE")
    assert result["source"] == "nse_bse_api/bse"


def test_get_best_quote_both_fail():
    adapter = NseBseApiAdapter()
    with patch.object(adapter, "get_quote", return_value={"ok": False, "data": None, "error": "fail"}):
        with patch.object(adapter, "get_bse_quote_by_symbol",
                          return_value={"ok": False, "data": None, "error": "fail2"}):
            result = adapter.get_best_quote("RELIANCE")
    assert result["ok"] is False


# ── _empty_result ─────────────────────────────────────────────────────────────

def test_empty_result_structure():
    r = _empty_result("test error")
    assert r["ok"] is False
    assert r["stale"] is True
    assert r["data"] is None
    assert r["error"] == "test error"
    assert r["source"] == "nse_bse_api"

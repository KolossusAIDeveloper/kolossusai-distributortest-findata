"""Unit tests for findata/data/hybrid_fetcher.py"""

from __future__ import annotations

import json
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _old_iso(seconds: int = 1800) -> str:
    from datetime import timedelta
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()


# ---------------------------------------------------------------------------
# _data_status
# ---------------------------------------------------------------------------

def test_data_status_fresh():
    from findata.data.hybrid_fetcher import _data_status
    assert _data_status(_now_iso()) == "fresh"


def test_data_status_delayed():
    from findata.data.hybrid_fetcher import _data_status
    ts = _old_iso(300)  # 5 min
    result = _data_status(ts)
    assert result in ("fresh", "delayed")


def test_data_status_stale():
    from findata.data.hybrid_fetcher import _data_status
    assert _data_status(_old_iso(1800)) == "stale"


def test_data_status_none():
    from findata.data.hybrid_fetcher import _data_status
    assert _data_status(None) == "unavailable"


def test_data_status_empty():
    from findata.data.hybrid_fetcher import _data_status
    assert _data_status("") == "unavailable"


# ---------------------------------------------------------------------------
# _is_stale
# ---------------------------------------------------------------------------

def test_is_stale_fresh():
    from findata.data.hybrid_fetcher import _is_stale
    assert _is_stale(_now_iso()) is False


def test_is_stale_old():
    from findata.data.hybrid_fetcher import _is_stale
    assert _is_stale(_old_iso(1800)) is True


def test_is_stale_none():
    from findata.data.hybrid_fetcher import _is_stale
    assert _is_stale(None) is True


# ---------------------------------------------------------------------------
# In-memory live cache
# ---------------------------------------------------------------------------

def test_live_cache_set_and_get():
    from findata.data.hybrid_fetcher import _live_cache_get, _live_cache_set, clear_live_cache
    clear_live_cache()
    _live_cache_set("test_key", {"foo": "bar"})
    result = _live_cache_get("test_key")
    assert result == {"foo": "bar"}


def test_live_cache_miss():
    from findata.data.hybrid_fetcher import _live_cache_get, clear_live_cache
    clear_live_cache()
    assert _live_cache_get("nonexistent") is None


def test_live_cache_clear():
    from findata.data.hybrid_fetcher import _live_cache_get, _live_cache_set, clear_live_cache
    _live_cache_set("k", {"v": 1})
    clear_live_cache()
    assert _live_cache_get("k") is None


def test_live_cache_ttl_expired(monkeypatch):
    """Cache entry older than TTL should be treated as a miss."""
    from findata.data import hybrid_fetcher as hf
    hf.clear_live_cache()
    hf._live_cache_set("ttl_key", {"x": 1})
    # Monkey-patch TTL to 0 seconds
    monkeypatch.setattr(hf, "LIVE_CACHE_TTL_SECONDS", 0)
    time.sleep(0.01)
    assert hf._live_cache_get("ttl_key") is None


# ---------------------------------------------------------------------------
# _read_state_file
# ---------------------------------------------------------------------------

def test_read_state_file_exists(tmp_path, monkeypatch):
    from findata.data import hybrid_fetcher as hf
    monkeypatch.setattr(hf, "STATE_DIR", tmp_path)
    state = {"stage": "levels_locked", "locked_tips": [], "last_updated": _now_iso()}
    (tmp_path / "2026-01-15.json").write_text(json.dumps(state))
    result = hf._read_state_file("2026-01-15")
    assert result["stage"] == "levels_locked"


def test_read_state_file_missing(tmp_path, monkeypatch):
    from findata.data import hybrid_fetcher as hf
    monkeypatch.setattr(hf, "STATE_DIR", tmp_path)
    assert hf._read_state_file("2026-01-15") is None


def test_read_state_file_corrupt(tmp_path, monkeypatch):
    from findata.data import hybrid_fetcher as hf
    monkeypatch.setattr(hf, "STATE_DIR", tmp_path)
    (tmp_path / "2026-01-15.json").write_text("not json {{{")
    assert hf._read_state_file("2026-01-15") is None


# ---------------------------------------------------------------------------
# HybridDataFetcher — cache-hit path (no live fetch)
# ---------------------------------------------------------------------------

def _make_fresh_state(tmp_path: Path, tips: list | None = None) -> dict:
    state = {
        "last_updated": _now_iso(),
        "stage": "levels_locked",
        "locked_tips": tips or [],
        "watchlist": [],
        "vetoed_symbols": [],
        "avoid_today": [],
        "market_mood": "BULLISH",
        "mood_score": 0.6,
        "expected_gap_pct": 0.3,
        "morning_brief": "Test brief",
        "key_events": [],
        "high_severity_alerts": [],
    }
    (tmp_path / "2026-01-15.json").write_text(json.dumps(state))
    return state


def test_get_tips_cache_hit_fresh(tmp_path, monkeypatch):
    from findata.data import hybrid_fetcher as hf
    monkeypatch.setattr(hf, "STATE_DIR", tmp_path)
    monkeypatch.setattr(hf, "FEEDS_DIR", tmp_path / "feeds")
    _make_fresh_state(tmp_path)
    fetcher = hf.HybridDataFetcher("2026-01-15")
    tips = fetcher.get_tips_today()
    assert tips["paper_mode"] is True
    assert tips["data_status"] == "fresh"
    assert "risk_warning" in tips
    assert "entry" not in str(tips)  # no level re-derivation


def test_get_tips_locked_levels_not_re_derived(tmp_path, monkeypatch):
    """Locked levels in state file must be returned verbatim — never re-computed."""
    from findata.data import hybrid_fetcher as hf
    monkeypatch.setattr(hf, "STATE_DIR", tmp_path)
    monkeypatch.setattr(hf, "FEEDS_DIR", tmp_path / "feeds")
    locked = [{"symbol": "RELIANCE", "entry": 2800.0, "sl": 2770.0, "t1": 2850.0, "t2": 2900.0}]
    _make_fresh_state(tmp_path, tips=locked)
    fetcher = hf.HybridDataFetcher("2026-01-15")
    tips = fetcher.get_tips_today()
    assert tips["tips"][0]["entry"] == 2800.0
    assert tips["tips"][0]["sl"] == 2770.0


def test_get_home_snapshot_cache_hit(tmp_path, monkeypatch):
    from findata.data import hybrid_fetcher as hf
    monkeypatch.setattr(hf, "STATE_DIR", tmp_path)
    monkeypatch.setattr(hf, "FEEDS_DIR", tmp_path / "feeds")
    _make_fresh_state(tmp_path)
    fetcher = hf.HybridDataFetcher("2026-01-15")
    home = fetcher.get_home_snapshot()
    assert home["paper_mode"] is True
    assert home["data_status"] in ("fresh", "delayed", "stale", "unavailable")
    assert home["hybrid_live_fetch"] is False  # cache was fresh, no live fetch needed


def test_get_market_snapshot_no_crash(tmp_path, monkeypatch):
    from findata.data import hybrid_fetcher as hf
    monkeypatch.setattr(hf, "STATE_DIR", tmp_path)
    monkeypatch.setattr(hf, "FEEDS_DIR", tmp_path / "feeds")
    fetcher = hf.HybridDataFetcher("2026-01-15")
    market = fetcher.get_market_snapshot()
    assert "us_markets" in market
    assert "asia_markets" in market
    assert "fii_dii" in market


# ---------------------------------------------------------------------------
# HybridDataFetcher — cache-miss path (live fetch triggered)
# ---------------------------------------------------------------------------

def test_get_home_snapshot_triggers_live_fetch_when_stale(tmp_path, monkeypatch):
    """When state is stale, hybrid_live_fetch should be True after a successful live fetch."""
    from findata.data import hybrid_fetcher as hf
    monkeypatch.setattr(hf, "STATE_DIR", tmp_path)
    monkeypatch.setattr(hf, "FEEDS_DIR", tmp_path / "feeds")
    # Write a stale state file
    stale_state = {
        "last_updated": _old_iso(2000),
        "stage": "pre_market",
        "locked_tips": [],
        "watchlist": [],
        "vetoed_symbols": [],
        "avoid_today": [],
    }
    (tmp_path / "2026-01-15.json").write_text(json.dumps(stale_state))

    mock_indices = {
        "nifty50":   {"price": 24500.0, "change_pct": 0.5},
        "banknifty": {"price": 51000.0, "change_pct": 0.3},
        "india_vix": {"price": 13.5,    "change_pct": -1.0},
        "fetched_at": _now_iso(),
        "source": "yfinance_live",
    }
    with patch.object(hf, "_fetch_live_indices", return_value=mock_indices):
        fetcher = hf.HybridDataFetcher("2026-01-15")
        home = fetcher.get_home_snapshot()

    assert home["hybrid_live_fetch"] is True
    assert home["data_status"] == "fresh"
    assert home["nifty"]["price"] == 24500.0


def test_get_home_snapshot_no_state_file(tmp_path, monkeypatch):
    """With no state file and failed live fetch, snapshot should still return without crashing."""
    from findata.data import hybrid_fetcher as hf
    monkeypatch.setattr(hf, "STATE_DIR", tmp_path)
    monkeypatch.setattr(hf, "FEEDS_DIR", tmp_path / "feeds")
    with patch.object(hf, "_fetch_live_indices", return_value=None):
        fetcher = hf.HybridDataFetcher("2026-01-15")
        home = fetcher.get_home_snapshot()
    assert home["paper_mode"] is True
    assert home["data_status"] == "unavailable"


# ---------------------------------------------------------------------------
# force_refresh
# ---------------------------------------------------------------------------

def test_force_refresh_clears_cache_and_fetches(tmp_path, monkeypatch):
    from findata.data import hybrid_fetcher as hf
    monkeypatch.setattr(hf, "STATE_DIR", tmp_path)
    monkeypatch.setattr(hf, "FEEDS_DIR", tmp_path / "feeds")
    hf._live_cache_set("live_indices", {"stale": True})

    mock_indices = {"source": "yfinance_live", "fetched_at": _now_iso()}
    mock_us      = {"source": "yfinance_live", "fetched_at": _now_iso()}
    mock_usdinr  = {"source": "yfinance_live", "rate": 84.5, "fetched_at": _now_iso()}

    with (
        patch.object(hf, "_fetch_live_indices",   return_value=mock_indices),
        patch.object(hf, "_fetch_live_us_markets", return_value=mock_us),
        patch.object(hf, "_fetch_live_usdinr",    return_value=mock_usdinr),
    ):
        fetcher = hf.HybridDataFetcher()
        result = fetcher.force_refresh()

    assert result["cache_cleared"] is True
    assert result["indices_source"] == "yfinance_live"
    assert "refreshed_at" in result


def test_force_refresh_handles_failed_fetch(tmp_path, monkeypatch):
    from findata.data import hybrid_fetcher as hf
    monkeypatch.setattr(hf, "STATE_DIR", tmp_path)
    monkeypatch.setattr(hf, "FEEDS_DIR", tmp_path / "feeds")
    with (
        patch.object(hf, "_fetch_live_indices",   return_value=None),
        patch.object(hf, "_fetch_live_us_markets", return_value=None),
        patch.object(hf, "_fetch_live_usdinr",    return_value=None),
    ):
        fetcher = hf.HybridDataFetcher()
        result = fetcher.force_refresh()

    assert result["cache_cleared"] is True
    assert result["indices_source"] == "unavailable"
    assert result["us_markets_source"] == "unavailable"


# ---------------------------------------------------------------------------
# _market_status_now
# ---------------------------------------------------------------------------

def test_market_status_returns_string():
    from findata.data.hybrid_fetcher import _market_status_now
    status = _market_status_now()
    assert status in ("pre_open", "pre_open_session", "open", "closed", "closed_weekend")

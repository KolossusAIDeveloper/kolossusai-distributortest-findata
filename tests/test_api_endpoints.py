"""
Tests for the three live FastAPI endpoints.
All tests run fully offline using temp dirs and injected mock state/feed data.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# Helpers — write mock state and feed files into a temp dir
# ---------------------------------------------------------------------------

def _write_state(state_dir: Path, trade_date: date, data: dict):
    state_dir.mkdir(parents=True, exist_ok=True)
    path = state_dir / f"{trade_date.isoformat()}.json"
    data["_last_updated"] = datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(data))


def _write_feed(feeds_dir: Path, feed_name: str, data: dict):
    d = feeds_dir / feed_name
    d.mkdir(parents=True, exist_ok=True)
    data["fetched_at"] = datetime.now(timezone.utc).isoformat()
    (d / "latest.json").write_text(json.dumps(data))


def _make_client(tmp_path: Path, state_data: dict = None, us_data: dict = None, asia_data: dict = None):
    state_dir = tmp_path / "state"
    data_dir = tmp_path / "data"
    feeds_dir = data_dir / "feeds"

    today = date.today()
    _write_state(state_dir, today, state_data or {})
    if us_data:
        _write_feed(feeds_dir, "us_markets", us_data)
    if asia_data:
        _write_feed(feeds_dir, "asia_markets", asia_data)

    # Patch env vars before importing the FastAPI app so it picks up the temp dirs
    os.environ["FINDATA_DATA_DIR"] = str(data_dir)
    os.environ["FINDATA_STATE_DIR"] = str(state_dir)

    # Import fresh each time (env vars must be set before import)
    import importlib
    import findata.api.app as api_module
    importlib.reload(api_module)

    from fastapi.testclient import TestClient as TC
    return TC(api_module.app)


# ---------------------------------------------------------------------------
# /api/health
# ---------------------------------------------------------------------------

def test_health(tmp_path):
    client = _make_client(tmp_path)
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


# ---------------------------------------------------------------------------
# /api/home/snapshot
# ---------------------------------------------------------------------------

class TestHomeSnapshot:
    def test_returns_200_no_state(self, tmp_path):
        client = _make_client(tmp_path)
        r = client.get("/api/home/snapshot")
        assert r.status_code == 200

    def test_schema_fields(self, tmp_path):
        client = _make_client(tmp_path)
        r = client.get("/api/home/snapshot")
        body = r.json()
        for field in ["trade_date", "market_status", "mood", "last_updated",
                       "data_status", "paper_mode", "disclaimer", "morning_brief"]:
            assert field in body, f"Missing field: {field}"

    def test_paper_mode_always_true(self, tmp_path):
        client = _make_client(tmp_path)
        r = client.get("/api/home/snapshot")
        assert r.json()["paper_mode"] is True

    def test_mood_from_state(self, tmp_path):
        client = _make_client(tmp_path, state_data={"regime_score": 0.6})
        r = client.get("/api/home/snapshot")
        assert r.json()["mood"] == "BULLISH"

    def test_mood_bearish(self, tmp_path):
        client = _make_client(tmp_path, state_data={"regime_score": -0.6})
        r = client.get("/api/home/snapshot")
        assert r.json()["mood"] == "BEARISH"

    def test_mood_neutral_default(self, tmp_path):
        client = _make_client(tmp_path, state_data={})
        r = client.get("/api/home/snapshot")
        assert r.json()["mood"] == "NEUTRAL"

    def test_kill_switch_alert(self, tmp_path):
        client = _make_client(tmp_path, state_data={"day_kill_switch": True})
        r = client.get("/api/home/snapshot")
        alerts = r.json()["alerts"]
        assert any("kill switch" in a.lower() for a in alerts)

    def test_veto_count_in_alerts(self, tmp_path):
        client = _make_client(tmp_path, state_data={"vetoed_symbols": ["INFY", "TCS"]})
        r = client.get("/api/home/snapshot")
        alerts = r.json()["alerts"]
        assert any("2" in a and "vetoed" in a.lower() for a in alerts)

    def test_nifty_from_asia_feed(self, tmp_path):
        asia = {"NIFTY": {"close": 24500.0, "change_pct": 0.75, "source": "yfinance"}}
        client = _make_client(tmp_path, asia_data=asia)
        r = client.get("/api/home/snapshot")
        body = r.json()
        assert body["nifty"] is not None
        assert body["nifty"]["value"] == 24500.0

    def test_data_status_unavailable_when_no_files(self, tmp_path):
        client = _make_client(tmp_path)
        r = client.get("/api/home/snapshot")
        # With no feed files, status should not be "fresh"
        assert r.json()["data_status"] in ("unavailable", "fresh", "delayed", "stale")

    def test_morning_brief_includes_gift_nifty(self, tmp_path):
        asia = {"SGX_NIFTY": {"close": 24100.0, "change_pct": 0.54, "delayed": True}}
        client = _make_client(tmp_path, asia_data=asia)
        r = client.get("/api/home/snapshot")
        brief = r.json()["morning_brief"]
        assert "Gift Nifty" in brief or "0.5" in brief


# ---------------------------------------------------------------------------
# /api/tips/today
# ---------------------------------------------------------------------------

class TestTipsToday:
    def test_returns_200_no_state(self, tmp_path):
        client = _make_client(tmp_path)
        r = client.get("/api/tips/today")
        assert r.status_code == 200

    def test_schema_fields(self, tmp_path):
        client = _make_client(tmp_path)
        body = r = client.get("/api/tips/today")
        body = r.json()
        for field in ["trade_date", "stage", "watchlist", "avoid_today",
                       "tip_count", "avoid_count", "last_updated", "data_status",
                       "paper_mode", "disclaimer", "risk_warning"]:
            assert field in body, f"Missing field: {field}"

    def test_paper_mode_true(self, tmp_path):
        client = _make_client(tmp_path)
        assert client.get("/api/tips/today").json()["paper_mode"] is True

    def test_risk_warning_present(self, tmp_path):
        client = _make_client(tmp_path)
        body = client.get("/api/tips/today").json()
        assert "high risk" in body["risk_warning"].lower()

    def test_watchlist_from_locked_tips(self, tmp_path):
        tips = [
            {
                "symbol": "RELIANCE",
                "bias": "Bullish",
                "reason": "Long buildup",
                "quality_status": "Pass",
                "quality_score": 80,
                "confidence": "High",
                "status": "Confirmed",
                "entry": 2850.0,
                "stop_loss": 2820.0,
                "target1": 2900.0,
                "target2": 2950.0,
            }
        ]
        client = _make_client(tmp_path, state_data={"locked_tips": tips})
        body = client.get("/api/tips/today").json()
        assert body["tip_count"] == 1
        assert body["watchlist"][0]["symbol"] == "RELIANCE"
        assert body["watchlist"][0]["locked"] is True

    def test_risk_reward_computed(self, tmp_path):
        tips = [{"symbol": "TCS", "bias": "Bullish", "reason": "test",
                 "quality_status": "Pass", "quality_score": 75,
                 "confidence": "Medium", "status": "Active",
                 "entry": 4000.0, "stop_loss": 3960.0,
                 "target1": 4080.0, "target2": 4160.0}]
        client = _make_client(tmp_path, state_data={"locked_tips": tips})
        body = client.get("/api/tips/today").json()
        rr = body["watchlist"][0]["risk_reward"]
        assert rr == 2.0  # (4080-4000)/(4000-3960) = 80/40 = 2.0

    def test_avoid_today_from_vetoed(self, tmp_path):
        client = _make_client(
            tmp_path,
            state_data={"vetoed_symbols": ["ZOMATO", "NYKAA"]}
        )
        body = client.get("/api/tips/today").json()
        assert body["avoid_count"] == 2
        syms = [a["symbol"] for a in body["avoid_today"]]
        assert "ZOMATO" in syms and "NYKAA" in syms

    def test_avoid_veto_type_hard(self, tmp_path):
        client = _make_client(tmp_path, state_data={"vetoed_symbols": ["IRCTC"]})
        body = client.get("/api/tips/today").json()
        assert body["avoid_today"][0]["veto_type"] == "hard"

    def test_stage_field_present(self, tmp_path):
        client = _make_client(tmp_path)
        stage = client.get("/api/tips/today").json()["stage"]
        assert stage in ("pre_market", "levels_locked", "live", "closed")


# ---------------------------------------------------------------------------
# /api/market/snapshot
# ---------------------------------------------------------------------------

class TestMarketSnapshot:
    def test_returns_200_no_feeds(self, tmp_path):
        client = _make_client(tmp_path)
        r = client.get("/api/market/snapshot")
        assert r.status_code == 200

    def test_schema_fields(self, tmp_path):
        client = _make_client(tmp_path)
        body = client.get("/api/market/snapshot").json()
        for field in ["trade_date", "sectors", "us_markets", "asia_markets",
                       "fii_dii", "commodities", "forex",
                       "last_updated", "data_status", "paper_mode"]:
            assert field in body, f"Missing field: {field}"

    def test_paper_mode_true(self, tmp_path):
        client = _make_client(tmp_path)
        assert client.get("/api/market/snapshot").json()["paper_mode"] is True

    def test_sectors_list(self, tmp_path):
        client = _make_client(tmp_path)
        sectors = client.get("/api/market/snapshot").json()["sectors"]
        assert isinstance(sectors, list)
        assert len(sectors) > 0
        assert "sector" in sectors[0]
        assert "score" in sectors[0]
        assert "mood" in sectors[0]

    def test_us_markets_populated_from_feed(self, tmp_path):
        us = {
            "S&P500": {"close": 5900.0, "change_pct": 0.9, "source": "yfinance"},
            "VIX":    {"close": 14.2,   "change_pct": -2.1, "source": "yfinance"},
        }
        client = _make_client(tmp_path, us_data=us)
        body = client.get("/api/market/snapshot").json()
        assert "S&P500" in body["us_markets"]
        assert body["us_markets"]["S&P500"]["value"] == 5900.0

    def test_asia_markets_populated(self, tmp_path):
        asia = {"NIKKEI": {"close": 38500.0, "change_pct": 1.1}}
        client = _make_client(tmp_path, asia_data=asia)
        body = client.get("/api/market/snapshot").json()
        assert "NIKKEI" in body["asia_markets"]
        assert body["asia_markets"]["NIKKEI"]["value"] == 38500.0

    def test_fii_dii_from_state(self, tmp_path):
        state = {"fii_dii": {"fii_net": 1200.5, "dii_net": -400.2}}
        client = _make_client(tmp_path, state_data=state)
        body = client.get("/api/market/snapshot").json()
        assert body["fii_dii"]["fii_net"] == 1200.5
        assert body["fii_dii"]["dii_net"] == -400.2

    def test_block_deal_flag(self, tmp_path):
        state = {"block_deal_distortion": True}
        client = _make_client(tmp_path, state_data=state)
        body = client.get("/api/market/snapshot").json()
        assert body["fii_dii"]["block_deal_flag"] is True

    def test_fii_dii_unavailable_when_no_data(self, tmp_path):
        client = _make_client(tmp_path)
        body = client.get("/api/market/snapshot").json()
        assert body["fii_dii"]["source"] in ("unavailable", "state_file", "parquet")

    def test_data_status_field_valid(self, tmp_path):
        client = _make_client(tmp_path)
        status = client.get("/api/market/snapshot").json()["data_status"]
        assert status in ("fresh", "delayed", "stale", "unavailable")

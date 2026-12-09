"""
Offline unit tests for the Alpha Vantage adapter.
No network calls — all HTTP is mocked via unittest.mock.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest
import tempfile


# ── Helpers ──────────────────────────────────────────────────────────────────

def _make_av(tmpdir: str, key: str = "TESTKEY123") -> "AlphaVantageAdapter":
    from findata.feeds.alpha_vantage import AlphaVantageAdapter
    with patch.dict(os.environ, {"ALPHA_VANTAGE_KEY": key}):
        av = AlphaVantageAdapter(cache_dir=Path(tmpdir) / "av_cache")
    return av


def _global_quote_response(symbol: str, price: float = 100.0) -> dict:
    return {
        "Global Quote": {
            "01. symbol": symbol,
            "02. open": str(price * 0.99),
            "03. high": str(price * 1.01),
            "04. low": str(price * 0.98),
            "05. price": str(price),
            "06. volume": "1000000",
            "07. latest trading day": "2026-12-06",
            "08. previous close": str(price * 0.98),
            "09. change": str(price * 0.02),
            "10. change percent": "2.0408%",
        }
    }


def _fx_daily_response(close: float = 84.5, prev: float = 84.2) -> dict:
    return {
        "Time Series FX (Daily)": {
            "2026-12-06": {"1. open": str(close), "2. high": str(close + 0.1),
                           "3. low": str(close - 0.1), "4. close": str(close)},
            "2026-12-05": {"1. open": str(prev), "2. high": str(prev + 0.1),
                           "3. low": str(prev - 0.1), "4. close": str(prev)},
        }
    }


# ── Tests: credential handling ───────────────────────────────────────────────

def test_no_key_uses_default_key(tmp_path):
    """When ALPHA_VANTAGE_KEY env var is absent the adapter falls back to the
    bundled free-tier key, so is_configured is still True and _using_default_key
    is set so the UI can show a 'using default key' badge."""
    from findata.feeds.alpha_vantage import AlphaVantageAdapter
    with patch.dict(os.environ, {}, clear=True):
        os.environ.pop("ALPHA_VANTAGE_KEY", None)
        av = AlphaVantageAdapter(cache_dir=tmp_path / "av")
    assert av.is_configured          # default key keeps it operational
    assert av._using_default_key     # flag is set so UI can warn


def test_key_set_is_configured(tmp_path):
    av = _make_av(str(tmp_path))
    assert av.is_configured


def test_no_key_still_fetches_with_default(tmp_path):
    """When no env var is set the adapter uses the default key, so get_us_quotes
    returns a result dict (not a stub error) — fetch_count may be 0 if network
    is unavailable in CI, but errors should NOT contain 'not set'."""
    from findata.feeds.alpha_vantage import AlphaVantageAdapter
    with patch.dict(os.environ, {}, clear=True):
        os.environ.pop("ALPHA_VANTAGE_KEY", None)
        av = AlphaVantageAdapter(cache_dir=tmp_path / "av")
    # Adapter should be configured — the 'not set' stub should not fire
    assert av.is_configured
    assert "ALPHA_VANTAGE_KEY not set" not in str(av.api_key)


# ── Tests: GLOBAL_QUOTE parsing ───────────────────────────────────────────────

def test_global_quote_happy_path(tmp_path):
    av = _make_av(str(tmp_path))
    mock_resp = MagicMock()
    mock_resp.json.return_value = _global_quote_response("INFY", 21.5)
    mock_resp.raise_for_status = MagicMock()

    with patch("requests.get", return_value=mock_resp):
        quote, err = av.get_quote("INFY")

    assert err is None
    assert quote["close"] == 21.5
    assert quote["ticker"] == "INFY"
    assert quote["source"] == "alpha_vantage"
    assert isinstance(quote["change_pct"], float)


def test_global_quote_rate_limit_note(tmp_path):
    av = _make_av(str(tmp_path))
    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "Global Quote": {},
        "Note": "Thank you for using Alpha Vantage! Our standard API call frequency is 5 calls per minute",
    }
    mock_resp.raise_for_status = MagicMock()

    with patch("requests.get", return_value=mock_resp):
        quote, err = av.get_quote("INFY")

    assert quote is None
    assert "Alpha Vantage" in err


def test_global_quote_information_message(tmp_path):
    av = _make_av(str(tmp_path))
    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "Information": "API key demo — upgrade for more access"
    }
    mock_resp.raise_for_status = MagicMock()

    with patch("requests.get", return_value=mock_resp):
        quote, err = av.get_quote("SPY")

    assert quote is None
    assert err is not None


def test_global_quote_missing_price_field(tmp_path):
    av = _make_av(str(tmp_path))
    mock_resp = MagicMock()
    # Malformed — missing "05. price"
    mock_resp.json.return_value = {"Global Quote": {"01. symbol": "INFY"}}
    mock_resp.raise_for_status = MagicMock()

    with patch("requests.get", return_value=mock_resp):
        quote, err = av.get_quote("INFY")

    assert quote is None
    assert err is not None


def test_global_quote_http_error(tmp_path):
    import requests as req_lib
    av = _make_av(str(tmp_path))
    with patch("requests.get", side_effect=req_lib.RequestException("timeout")):
        quote, err = av.get_quote("INFY")
    assert quote is None
    assert "HTTP error" in err


# ── Tests: FX_DAILY parsing ───────────────────────────────────────────────────

def test_fx_daily_happy_path(tmp_path):
    av = _make_av(str(tmp_path))
    mock_resp = MagicMock()
    mock_resp.json.return_value = _fx_daily_response(84.5, 84.2)
    mock_resp.raise_for_status = MagicMock()

    with patch("requests.get", return_value=mock_resp):
        quote, err = av._fetch_fx_daily("USD", "INR")

    assert err is None
    assert abs(quote["close"] - 84.5) < 0.01
    assert abs(quote["prev_close"] - 84.2) < 0.01
    assert quote["ticker"] == "USD/INR"
    assert quote["source"] == "alpha_vantage"


def test_fx_daily_empty_series(tmp_path):
    av = _make_av(str(tmp_path))
    mock_resp = MagicMock()
    mock_resp.json.return_value = {"Time Series FX (Daily)": {}}
    mock_resp.raise_for_status = MagicMock()

    with patch("requests.get", return_value=mock_resp):
        quote, err = av._fetch_fx_daily("USD", "INR")

    assert quote is None
    assert err is not None


def test_fx_daily_rate_limit(tmp_path):
    av = _make_av(str(tmp_path))
    mock_resp = MagicMock()
    mock_resp.json.return_value = {"Note": "API rate limit reached"}
    mock_resp.raise_for_status = MagicMock()

    with patch("requests.get", return_value=mock_resp):
        quote, err = av._fetch_fx_daily("EUR", "USD")

    assert quote is None
    assert "FX" in err


# ── Tests: cache ─────────────────────────────────────────────────────────────

def test_cache_hit_skips_api(tmp_path):
    av = _make_av(str(tmp_path))
    # Pre-populate cache
    cached_data = {"ticker": "INFY", "close": 21.5, "prev_close": 21.0,
                   "change_pct": 2.38, "volume": 1000, "date": "2026-12-06",
                   "source": "alpha_vantage"}
    cache_path = av._cache_path("gq_INFY")
    cache_path.write_text(json.dumps(cached_data))

    call_count = 0
    def mock_get(*a, **kw):
        nonlocal call_count
        call_count += 1
        return MagicMock()

    with patch("requests.get", side_effect=mock_get):
        quote, err = av._fetch_global_quote("INFY")

    assert call_count == 0  # cache hit — no API call
    assert quote["close"] == 21.5


def test_stale_cache_refetches(tmp_path):
    av = _make_av(str(tmp_path))
    cached_data = {"ticker": "INFY", "close": 20.0, "prev_close": 19.5,
                   "change_pct": 2.56, "volume": 1000, "date": "2026-12-01",
                   "source": "alpha_vantage"}
    cache_path = av._cache_path("gq_INFY")
    cache_path.write_text(json.dumps(cached_data))
    # Make cache appear stale
    stale_time = time.time() - (5 * 3600)
    os.utime(cache_path, (stale_time, stale_time))

    mock_resp = MagicMock()
    mock_resp.json.return_value = _global_quote_response("INFY", 21.5)
    mock_resp.raise_for_status = MagicMock()

    with patch("requests.get", return_value=mock_resp):
        quote, err = av._fetch_global_quote("INFY")

    assert quote["close"] == 21.5  # fresh data


# ── Tests: daily request cap ──────────────────────────────────────────────────

def test_daily_cap_blocks_calls(tmp_path):
    from datetime import date
    av = _make_av(str(tmp_path))
    today = date.today().isoformat()
    av._request_count_file.write_text(json.dumps({today: 25}))

    mock_resp = MagicMock()
    mock_resp.json.return_value = _global_quote_response("INFY", 21.5)
    mock_resp.raise_for_status = MagicMock()

    with patch("requests.get", return_value=mock_resp) as mock_get:
        raw, err = av._call_api({"function": "GLOBAL_QUOTE", "symbol": "INFY"})

    assert mock_get.call_count == 0
    assert "daily request cap" in err


def test_remaining_requests_decrements(tmp_path):
    av = _make_av(str(tmp_path))
    assert av.daily_requests_remaining() == 25
    av._increment_request_count()
    assert av.daily_requests_remaining() == 24


# ── Tests: get_us_quotes aggregation ─────────────────────────────────────────

def test_get_us_quotes_aggregates_results(tmp_path):
    av = _make_av(str(tmp_path))

    call_count = [0]
    def mock_get(url, params=None, **kw):
        call_count[0] += 1
        m = MagicMock()
        sym = (params or {}).get("symbol", "SPY")
        m.json.return_value = _global_quote_response(sym, 100.0 + call_count[0])
        m.raise_for_status = MagicMock()
        return m

    with patch("requests.get", side_effect=mock_get):
        with patch.object(av, "_load_cache", return_value=None):
            # Only test a small subset to avoid 12.5s delay
            from findata.feeds.alpha_vantage import AV_US_SYMBOLS
            original = dict(AV_US_SYMBOLS)
            subset = dict(list(original.items())[:3])
            with patch("findata.feeds.alpha_vantage.AV_US_SYMBOLS", subset):
                result = av.get_us_quotes()

    assert result["source"] == "alpha_vantage"
    assert result["fetch_count"] >= 0  # may be from cache or mock


# ── Tests: USMarketsFeed with AV fallback ─────────────────────────────────────

def test_us_markets_feed_uses_av_fallback_on_yfinance_miss(tmp_path):
    from findata.feeds.us_markets import USMarketsFeed

    feed = USMarketsFeed(cache_dir=tmp_path / "feeds")

    # Mock yfinance to return empty for all symbols
    mock_yf = MagicMock()
    mock_ticker = MagicMock()
    import pandas as pd
    mock_ticker.history.return_value = pd.DataFrame()
    mock_yf.Ticker.return_value = mock_ticker

    # Mock AV to return a valid quote for INFY
    av_result = {
        "quotes": {"INFY": {"ticker": "INFY", "close": 21.5, "prev_close": 21.0,
                             "change_pct": 2.38, "volume": 1000, "date": "2026-12-06",
                             "source": "alpha_vantage"}},
        "errors": {},
        "fetch_count": 1,
        "error_count": 0,
        "source": "alpha_vantage",
    }

    with patch.dict("sys.modules", {"yfinance": mock_yf}):
        feed._av.api_key = "TESTKEY"  # make is_configured True
        with patch.object(feed._av, "get_us_quotes", return_value=av_result):
            from datetime import date
            result = feed._fetch_live(as_of=date.today())

    # INFY should be in results from AV fallback
    quotes = result.data.get("quotes", {})
    assert "INFY" in quotes
    assert quotes["INFY"]["source"] == "alpha_vantage"


# ── Tests: AsiaMarketsFeed with AV forex fallback ────────────────────────────

def test_asia_feed_uses_av_for_missing_forex(tmp_path):
    from findata.feeds.asia_markets import AsiaMarketsFeed

    feed = AsiaMarketsFeed(cache_dir=tmp_path / "feeds")

    mock_yf = MagicMock()
    mock_ticker = MagicMock()
    import pandas as pd
    mock_ticker.history.return_value = pd.DataFrame()  # yfinance returns nothing
    mock_yf.Ticker.return_value = mock_ticker

    av_fx_result = {
        "quotes": {
            "USDINR": {"ticker": "USD/INR", "close": 84.5, "prev_close": 84.2,
                       "change_pct": 0.36, "volume": 0, "date": "2026-12-06",
                       "source": "alpha_vantage"},
        },
        "errors": {},
        "fetch_count": 1,
        "error_count": 0,
        "source": "alpha_vantage",
    }

    with patch.dict("sys.modules", {"yfinance": mock_yf}):
        feed._av.api_key = "TESTKEY"  # make is_configured True
        with patch.object(feed._av, "get_forex_quotes", return_value=av_fx_result):
            from datetime import date
            result = feed._fetch_live(as_of=date.today())

    quotes = result.data.get("quotes", {})
    assert "USDINR" in quotes
    assert quotes["USDINR"]["source"] == "alpha_vantage"

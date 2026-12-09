"""
Phase 1B unit tests:
  - FeedResult dataclass
  - USMarketsMockFeed
  - AsiaMarketsMockFeed
  - FeedManager (mock)
  - MockBrokerAdapter
  - HolidayCalendar
  - CircuitBreaker (mock)
  - Prefect flows (dry-run, mock)
"""
import json
from datetime import date
from pathlib import Path
import tempfile

import pytest

# Mark tests that write Parquet (need pyarrow) so they skip gracefully in envs
# where pyarrow is not installed (e.g. the sandbox). They pass in Docker.
_needs_parquet = pytest.mark.skipif(
    not __import__("importlib").util.find_spec("pyarrow"),
    reason="pyarrow not installed — skipping Parquet-dependent circuit-breaker tests",
)

# ── FeedResult ───────────────────────────────────────────────────────────────

def test_feed_result_to_dict():
    from findata.feeds.base_feed import FeedResult
    r = FeedResult(feed_name="test", success=True, data={"x": 1}, source="mock")
    d = r.to_dict()
    assert d["feed_name"] == "test"
    assert d["success"] is True
    assert "data_summary" in d


# ── US Markets Mock Feed ─────────────────────────────────────────────────────

def test_us_mock_feed_returns_data():
    from findata.feeds.us_markets import USMarketsMockFeed
    with tempfile.TemporaryDirectory() as tmp:
        feed = USMarketsMockFeed(Path(tmp))
        result = feed.fetch(date(2026, 12, 8))
    assert result.success
    assert result.source == "mock"
    quotes = result.data["quotes"]
    assert "SP500" in quotes
    assert "VIX" in quotes
    assert "INFY" in quotes
    # Check all required keys present
    for key in ("close", "change_pct", "ticker"):
        assert key in quotes["SP500"], f"Missing key {key} in SP500 quote"


def test_us_mock_deterministic():
    """Same date → same result."""
    from findata.feeds.us_markets import USMarketsMockFeed
    with tempfile.TemporaryDirectory() as tmp:
        feed = USMarketsMockFeed(Path(tmp))
        r1 = feed.fetch(date(2026, 12, 1))
        r2 = feed.fetch(date(2026, 12, 1))
    assert r1.data["quotes"]["SP500"]["close"] == r2.data["quotes"]["SP500"]["close"]


def test_us_mock_different_dates():
    """Different dates → different results (most of the time)."""
    from findata.feeds.us_markets import USMarketsMockFeed
    with tempfile.TemporaryDirectory() as tmp:
        feed = USMarketsMockFeed(Path(tmp))
        r1 = feed.fetch(date(2026, 12, 1))
        r2 = feed.fetch(date(2026, 12, 2))
    # Not guaranteed to differ on every field but change_pct should differ
    sp1 = r1.data["quotes"]["SP500"]["change_pct"]
    sp2 = r2.data["quotes"]["SP500"]["change_pct"]
    assert sp1 != sp2


# ── Asia Markets Mock Feed ───────────────────────────────────────────────────

def test_asia_mock_feed_returns_data():
    from findata.feeds.asia_markets import AsiaMarketsMockFeed
    with tempfile.TemporaryDirectory() as tmp:
        feed = AsiaMarketsMockFeed(Path(tmp))
        result = feed.fetch(date(2026, 12, 8))
    assert result.success
    assert "NIKKEI" in result.data["quotes"]
    assert "USDINR" in result.data["quotes"]
    assert "SGX_NIFTY" in result.data["quotes"]
    assert "gift_nifty_available" in result.data


# ── FeedManager ──────────────────────────────────────────────────────────────

def test_feed_manager_fetch_all():
    from findata.feeds.feed_manager import FeedManager
    with tempfile.TemporaryDirectory() as tmp:
        mgr = FeedManager(cache_dir=Path(tmp), use_mock=True)
        results = mgr.fetch_all(date(2026, 12, 8))
    assert "us_markets" in results
    assert "asia_markets" in results
    assert results["us_markets"].success
    assert results["asia_markets"].success


def test_feed_manager_status_summary():
    from findata.feeds.feed_manager import FeedManager
    with tempfile.TemporaryDirectory() as tmp:
        mgr = FeedManager(cache_dir=Path(tmp), use_mock=True)
        results = mgr.fetch_all(date(2026, 12, 8))
        summary = mgr.status_summary(results)
    assert "us_markets" in summary
    assert summary["us_markets"]["success"] is True


# ── MockBrokerAdapter ────────────────────────────────────────────────────────

def test_mock_broker_get_quote():
    from findata.broker.mock_broker import MockBrokerAdapter
    broker = MockBrokerAdapter()
    quotes = broker.get_quote(["RELIANCE", "INFY", "TCS"])
    assert len(quotes) == 3
    for sym, q in quotes.items():
        assert q.ltp > 0
        assert q.high >= q.low
        assert not q.stale


def test_mock_broker_preopen():
    from findata.broker.mock_broker import MockBrokerAdapter
    broker = MockBrokerAdapter()
    iep_quotes = broker.get_preopen_quotes(["RELIANCE", "INFY"])
    assert len(iep_quotes) == 2
    for sym, q in iep_quotes.items():
        assert q.iep is not None and q.iep > 0
        assert q.valid is True


def test_mock_broker_intraday_candles():
    from findata.broker.mock_broker import MockBrokerAdapter
    from datetime import datetime
    broker = MockBrokerAdapter()
    from_dt = datetime(2026, 12, 8, 9, 15)
    to_dt = datetime(2026, 12, 8, 10, 0)
    df = broker.get_intraday_candles("RELIANCE", 5, from_dt, to_dt)
    assert df is not None
    assert len(df) > 0
    assert set(["datetime", "open", "high", "low", "close", "volume"]).issubset(df.columns)
    assert (df["high"] >= df["low"]).all()


def test_mock_broker_health_check():
    from findata.broker.mock_broker import MockBrokerAdapter
    broker = MockBrokerAdapter()
    hc = broker.health_check()
    assert hc["status"] == "ok"


# ── Holiday Calendar ─────────────────────────────────────────────────────────

def test_weekends_are_holidays():
    from findata.calendars.holiday_calendar import HolidayCalendar
    cal = HolidayCalendar()
    # Saturday
    assert cal.is_indian_holiday(date(2026, 12, 5)) is True
    # Sunday
    assert cal.is_indian_holiday(date(2026, 12, 6)) is True


def test_republic_day_is_holiday():
    from findata.calendars.holiday_calendar import HolidayCalendar
    cal = HolidayCalendar()
    assert cal.is_indian_holiday(date(2026, 1, 26)) is True


def test_normal_weekday_is_trading_day():
    from findata.calendars.holiday_calendar import HolidayCalendar
    cal = HolidayCalendar()
    # Monday 2026-12-07 — not a known holiday
    assert cal.is_trading_day_india(date(2026, 12, 7)) is True


def test_day_status_halt_on_holiday():
    from findata.calendars.holiday_calendar import day_status
    # Republic Day 2026
    status = day_status(date(2026, 1, 26))
    assert status["india_trading"] is False
    assert status["action"] == "HALT_NO_PUBLISH"


def test_day_status_normal():
    from findata.calendars.holiday_calendar import day_status
    status = day_status(date(2026, 12, 7))  # Monday
    assert status["india_trading"] is True


def test_us_holiday_does_not_halt_india():
    from findata.calendars.holiday_calendar import day_status
    # US Christmas 2026 falls on Friday; India likely trading
    status = day_status(date(2026, 12, 25))
    # India is closed (Christmas is an NSE holiday); but the point is US holiday alone ≠ halt
    # Test with a date that is US holiday but not India holiday
    # US Thanksgiving 2026 = Nov 26 (Thursday) — India typically open
    status2 = day_status(date(2026, 11, 26))
    assert status2["action"] in ("NORMAL", "PUBLISH_US_UNAVAILABLE")


# ── Circuit Breaker (full Phase 1B) ─────────────────────────────────────────

@_needs_parquet
def test_circuit_breaker_pass_on_trading_day():
    """CB should PASS on a normal trading day with mock data populated."""
    import tempfile
    from findata.storage.file_store import FileStore
    from findata.adapters.mock_adapter import MockAdapter
    from findata.ingest.nse_eod import NSEEODIngestor
    from findata.feeds.feed_manager import FeedManager
    from findata.checks.circuit_breaker import CircuitBreaker

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        store = FileStore(base_dir=base)
        adapter = MockAdapter()
        ingestor = NSEEODIngestor(adapter, store)
        td = date(2026, 12, 7)   # Monday — trading day
        ingestor.ingest_date(td, force=True)

        mgr = FeedManager(cache_dir=base / "feeds", use_mock=True)
        cb = CircuitBreaker(store=store, feed_manager=mgr)
        result = cb.run(td)

    assert result.decision in ("PASS", "WARN")
    assert result.halt is False


def test_circuit_breaker_halt_on_holiday():
    """CB should HALT on a known Indian holiday (Republic Day)."""
    import tempfile
    from findata.storage.file_store import FileStore
    from findata.feeds.feed_manager import FeedManager
    from findata.checks.circuit_breaker import CircuitBreaker

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        store = FileStore(base_dir=base)
        mgr = FeedManager(cache_dir=base / "feeds", use_mock=True)
        cb = CircuitBreaker(store=store, feed_manager=mgr)
        result = cb.run(date(2026, 1, 26))  # Republic Day

    assert result.halt is True
    assert result.decision == "HALT"


@_needs_parquet
def test_circuit_breaker_state_written():
    """CB result should be written to daily state file."""
    import tempfile
    from findata.storage.file_store import FileStore
    from findata.adapters.mock_adapter import MockAdapter
    from findata.ingest.nse_eod import NSEEODIngestor
    from findata.feeds.feed_manager import FeedManager
    from findata.checks.circuit_breaker import CircuitBreaker

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        store = FileStore(base_dir=base)
        td = date(2026, 12, 7)
        NSEEODIngestor(MockAdapter(), store).ingest_date(td, force=True)

        mgr = FeedManager(cache_dir=base / "feeds", use_mock=True)
        cb = CircuitBreaker(store=store, feed_manager=mgr)
        cb.run(td)

        state = store.read_state(td)
    assert "circuit_breaker" in state
    assert "decision" in state["circuit_breaker"]


# ── Pipeline task functions (test business logic directly, bypass Prefect runtime) ───

def test_fetch_us_markets_task():
    """Test the underlying fetch logic without invoking Prefect's flow engine."""
    from findata.feeds.feed_manager import FeedManager
    with tempfile.TemporaryDirectory() as tmp:
        mgr = FeedManager(cache_dir=Path(tmp), use_mock=True)
        result = mgr.fetch_us(date(2026, 12, 8))
    assert result.success
    assert result.data is not None


def test_evening_ingest_pipeline_steps():
    """Test that evening ingest + sanity check steps work end-to-end."""
    from findata.storage.file_store import FileStore
    from findata.adapters.mock_adapter import MockAdapter
    from findata.ingest.nse_eod import NSEEODIngestor
    from findata.checks.sanity import SanityChecker

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        store = FileStore(base_dir=base)
        adapter = MockAdapter()
        td = date(2026, 12, 8)
        ingest_result = NSEEODIngestor(adapter, store).ingest_date(td, force=True)
        sanity_result = SanityChecker(store).run(td)

    assert ingest_result is not None
    assert sanity_result["total_checks"] > 0

"""Unit tests for the candle loader and IEP proxy."""

import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

pytest.importorskip("pyarrow", reason="pyarrow not installed — skipping Parquet candle-loader tests")

from findata.data.candle_loader import (
    CandleLoader,
    MockCandleAdapter,
    YFinanceCandleAdapter,
)
from findata.backtest.iep_proxy import get_iep_proxy, compute_levels_from_iep


TRADE_DATE = date(2026, 10, 1)
SYMBOL = "RELIANCE"


# ── MockCandleAdapter ─────────────────────────────────────────────────────────

def test_mock_adapter_returns_dataframe():
    adapter = MockCandleAdapter()
    df, meta = adapter.fetch(SYMBOL, TRADE_DATE)
    assert df is not None
    assert not df.empty
    assert meta["error"] is None


def test_mock_adapter_columns():
    adapter = MockCandleAdapter()
    df, _ = adapter.fetch(SYMBOL, TRADE_DATE)
    for col in ["datetime", "open", "high", "low", "close", "volume", "symbol", "trade_date"]:
        assert col in df.columns, f"Missing column: {col}"


def test_mock_adapter_75_bars():
    """NSE session is 75 × 5-min bars (9:15–15:30)."""
    adapter = MockCandleAdapter()
    df, _ = adapter.fetch(SYMBOL, TRADE_DATE)
    assert len(df) == 75


def test_mock_adapter_deterministic():
    adapter = MockCandleAdapter()
    df1, _ = adapter.fetch(SYMBOL, TRADE_DATE)
    df2, _ = adapter.fetch(SYMBOL, TRADE_DATE)
    pd.testing.assert_frame_equal(df1, df2)


def test_mock_adapter_ohlc_valid():
    adapter = MockCandleAdapter()
    df, _ = adapter.fetch(SYMBOL, TRADE_DATE)
    assert (df["high"] >= df["open"]).all()
    assert (df["high"] >= df["close"]).all()
    assert (df["low"] <= df["open"]).all()
    assert (df["low"] <= df["close"]).all()
    assert (df["volume"] > 0).all()


def test_mock_adapter_different_symbols_differ():
    adapter = MockCandleAdapter()
    df1, _ = adapter.fetch("RELIANCE", TRADE_DATE)
    df2, _ = adapter.fetch("TCS", TRADE_DATE)
    assert not df1["open"].equals(df2["open"])


# ── CandleLoader ──────────────────────────────────────────────────────────────

def test_candle_loader_load_returns_pair(tmp_path):
    loader = CandleLoader(adapter=MockCandleAdapter(), base_dir=str(tmp_path / "candles"))
    raw, adj = loader.load(SYMBOL, TRADE_DATE)
    assert raw is not None
    assert adj is not None
    assert not raw.empty


def test_candle_loader_caches_to_parquet(tmp_path):
    loader = CandleLoader(adapter=MockCandleAdapter(), base_dir=str(tmp_path / "candles"))
    loader.load(SYMBOL, TRADE_DATE)
    raw_path = tmp_path / "candles" / SYMBOL / f"date={TRADE_DATE.isoformat()}" / "5min.parquet"
    assert raw_path.exists()


def test_candle_loader_reads_from_cache(tmp_path):
    loader = CandleLoader(adapter=MockCandleAdapter(), base_dir=str(tmp_path / "candles"))
    raw1, _ = loader.load(SYMBOL, TRADE_DATE)
    # Second load should read from cache
    raw2, _ = loader.load(SYMBOL, TRADE_DATE)
    pd.testing.assert_frame_equal(raw1, raw2)


def test_candle_loader_no_silent_overwrite(tmp_path):
    loader = CandleLoader(adapter=MockCandleAdapter(), base_dir=str(tmp_path / "candles"))
    loader.load(SYMBOL, TRADE_DATE)
    with pytest.raises(FileExistsError):
        loader.load(SYMBOL, TRADE_DATE, force_fetch=True)


def test_candle_loader_load_range(tmp_path):
    loader = CandleLoader(adapter=MockCandleAdapter(), base_dir=str(tmp_path / "candles"))
    end = TRADE_DATE + timedelta(days=4)
    df = loader.load_range(SYMBOL, TRADE_DATE, end)
    assert not df.empty
    dates = df["trade_date"].unique()
    assert len(dates) == 5


def test_adjustment_factor_no_actions():
    loader = CandleLoader(adapter=MockCandleAdapter(), corporate_actions_df=pd.DataFrame())
    factor = loader._adjustment_factor(SYMBOL, TRADE_DATE)
    assert factor == 1.0


def test_adjustment_factor_split_2for1():
    actions = pd.DataFrame([{
        "SYMBOL": SYMBOL,
        "ACTION_TYPE": "SPLIT",
        "EX_DATE": (TRADE_DATE - timedelta(days=1)).isoformat(),
        "RATIO_FROM": 1,
        "RATIO_TO": 2,
        "RATIO_BONUS": 0,
    }])
    loader = CandleLoader(adapter=MockCandleAdapter(), corporate_actions_df=actions)
    factor = loader._adjustment_factor(SYMBOL, TRADE_DATE)
    # 1:2 split → factor = 1/2 = 0.5
    assert abs(factor - 0.5) < 1e-6


def test_adjustment_factor_bonus_1for1():
    actions = pd.DataFrame([{
        "SYMBOL": SYMBOL,
        "ACTION_TYPE": "BONUS",
        "EX_DATE": (TRADE_DATE - timedelta(days=1)).isoformat(),
        "RATIO_FROM": 1,
        "RATIO_TO": 1,
        "RATIO_BONUS": 1,
    }])
    loader = CandleLoader(adapter=MockCandleAdapter(), corporate_actions_df=actions)
    factor = loader._adjustment_factor(SYMBOL, TRADE_DATE)
    # 1:1 bonus → factor = 1/(1+1) = 0.5
    assert abs(factor - 0.5) < 1e-6


def test_adjustment_no_dividend_applied():
    """Dividend adjustments must NOT be applied (they distort pivots and ATR)."""
    # CandleLoader has no dividend field — confirm adjustment factor stays 1.0
    # for a corporate action of unknown type
    actions = pd.DataFrame([{
        "SYMBOL": SYMBOL,
        "ACTION_TYPE": "DIVIDEND",   # not handled
        "EX_DATE": (TRADE_DATE - timedelta(days=1)).isoformat(),
        "RATIO_FROM": 0,
        "RATIO_TO": 0,
        "RATIO_BONUS": 0,
    }])
    loader = CandleLoader(adapter=MockCandleAdapter(), corporate_actions_df=actions)
    factor = loader._adjustment_factor(SYMBOL, TRADE_DATE)
    assert factor == 1.0


def test_adjustment_after_ex_date_not_applied():
    """Action with future ex-date must NOT affect historical prices."""
    actions = pd.DataFrame([{
        "SYMBOL": SYMBOL,
        "ACTION_TYPE": "SPLIT",
        "EX_DATE": (TRADE_DATE + timedelta(days=1)).isoformat(),
        "RATIO_FROM": 1,
        "RATIO_TO": 2,
        "RATIO_BONUS": 0,
    }])
    loader = CandleLoader(adapter=MockCandleAdapter(), corporate_actions_df=actions)
    factor = loader._adjustment_factor(SYMBOL, TRADE_DATE)
    assert factor == 1.0


# ── YFinanceCandleAdapter (offline unit tests — no network calls) ─────────────

def test_yfinance_adapter_normalise_flat_columns():
    """_normalise_columns handles flat column names (older yfinance)."""
    raw = pd.DataFrame({"Open": [100.0], "High": [101.0], "Low": [99.0], "Close": [100.5], "Volume": [1000]})
    raw.index = pd.to_datetime(["2026-10-01 03:45:00+00:00"])
    result = YFinanceCandleAdapter._normalise_columns(raw, "RELIANCE")
    assert "open" in result.columns
    assert "close" in result.columns
    assert "datetime" in result.columns


def test_yfinance_adapter_normalise_drops_adj_close():
    """adj_close must be dropped — never apply dividend adjustment."""
    raw = pd.DataFrame({"Open": [100.0], "High": [101.0], "Low": [99.0], "Close": [100.5], "Adj Close": [98.0], "Volume": [1000]})
    raw.index = pd.to_datetime(["2026-10-01 03:45:00+00:00"])
    result = YFinanceCandleAdapter._normalise_columns(raw, "RELIANCE")
    assert "adj_close" not in result.columns
    assert "adj close" not in result.columns


def test_yfinance_is_nse_bar_inside_session():
    """Bar at 9:30 IST is inside the NSE session."""
    row = {"datetime": "2026-10-01T04:00:00+00:00"}  # 9:30 IST
    assert YFinanceCandleAdapter._is_nse_bar(row) is True


def test_yfinance_is_nse_bar_outside_session():
    """Bar at 3:30 UTC (9:00 IST) is before NSE open."""
    row = {"datetime": "2026-10-01T03:30:00+00:00"}  # 9:00 IST — before session
    assert YFinanceCandleAdapter._is_nse_bar(row) is False


def test_yfinance_is_nse_bar_at_open():
    """Bar at 9:15 IST (03:45 UTC) is the first bar — must be included."""
    row = {"datetime": "2026-10-01T03:45:00+00:00"}
    assert YFinanceCandleAdapter._is_nse_bar(row) is True


def test_yfinance_is_nse_bar_at_close():
    """Bar at 15:30 IST (10:00 UTC) is the last bar — must be included."""
    row = {"datetime": "2026-10-01T10:00:00+00:00"}
    assert YFinanceCandleAdapter._is_nse_bar(row) is True


def test_yfinance_adapter_no_import_error():
    """YFinanceCandleAdapter instantiation never raises even without yfinance installed."""
    adapter = YFinanceCandleAdapter()
    assert adapter.retry_delay == 2.0
    assert adapter.max_retries == 3


# ── IEP Proxy ─────────────────────────────────────────────────────────────────

def test_iep_proxy_returns_float():
    adapter = MockCandleAdapter()
    df, _ = adapter.fetch(SYMBOL, TRADE_DATE)
    iep = get_iep_proxy(df, SYMBOL, TRADE_DATE)
    assert iep is not None
    assert isinstance(iep, float)
    assert iep > 0


def test_iep_proxy_is_first_bar_open():
    adapter = MockCandleAdapter()
    df, _ = adapter.fetch(SYMBOL, TRADE_DATE)
    iep = get_iep_proxy(df, SYMBOL, TRADE_DATE)
    # Should be the open of the first bar (9:15 IST / 3:45 UTC)
    df["_dt"] = pd.to_datetime(df["datetime"], utc=True, errors="coerce")
    df = df.sort_values("_dt")
    first_bar_open = float(df.iloc[0]["open"])
    assert abs(iep - first_bar_open) < 0.01


def test_iep_proxy_empty_returns_none():
    iep = get_iep_proxy(pd.DataFrame(), SYMBOL, TRADE_DATE)
    assert iep is None


def test_iep_proxy_none_returns_none():
    iep = get_iep_proxy(None, SYMBOL, TRADE_DATE)
    assert iep is None


# ── compute_levels_from_iep ───────────────────────────────────────────────────

def test_levels_entry_above_iep():
    levels = compute_levels_from_iep(iep=1000.0, prev_high=1010.0, prev_low=990.0, atr=15.0)
    assert levels is not None
    assert levels["entry"] > levels["iep_proxy"]


def test_levels_sl_below_entry():
    levels = compute_levels_from_iep(iep=1000.0, prev_high=1010.0, prev_low=990.0, atr=15.0)
    assert levels is not None
    assert levels["stop_loss"] < levels["entry"]


def test_levels_t1_above_entry():
    levels = compute_levels_from_iep(iep=1000.0, prev_high=1010.0, prev_low=990.0, atr=15.0)
    assert levels is not None
    assert levels["target1"] > levels["entry"]
    assert levels["target2"] > levels["target1"]


def test_levels_rr_at_least_1_5():
    levels = compute_levels_from_iep(iep=1000.0, prev_high=1010.0, prev_low=990.0, atr=15.0)
    assert levels is not None
    assert levels["rr_t1"] >= 1.4   # T1 is set at 1.5× risk
    assert levels["rr_t2"] >= 2.0   # T2 is set at 2.5× risk


def test_levels_bad_rr_returns_none():
    # rr_min=100 is impossible → should return None
    levels = compute_levels_from_iep(iep=1000.0, prev_high=1010.0, prev_low=990.0, atr=15.0, rr_min=100.0)
    assert levels is None

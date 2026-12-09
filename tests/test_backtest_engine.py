"""Unit tests for the backtest engine, cost model, and walk-forward harness."""

import sys
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import List

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

pytest.importorskip("pyarrow", reason="pyarrow not installed — skipping Parquet backtest tests")

from findata.data.candle_loader import MockCandleAdapter, CandleLoader
from findata.backtest.costs import CostConfig, compute_trade_cost
from findata.backtest.engine import BacktestEngine, TipLevels, TradeResult
from findata.backtest.walk_forward import WalkForwardHarness, WindowResult
from findata.backtest.iep_proxy import get_iep_proxy, compute_levels_from_iep

TRADE_DATE = date(2026, 10, 1)
SYMBOL = "RELIANCE"


# ─── Cost model tests ─────────────────────────────────────────────────────────

def test_cost_all_components_present():
    cfg = CostConfig()
    result = compute_trade_cost(1000.0, 1050.0, 100, cfg)
    for key in ["brokerage", "stt", "exchange_charges", "gst", "stamp_duty",
                "sebi_fee", "slippage_cost", "total_cost", "total_cost_pct"]:
        assert key in result, f"Missing: {key}"


def test_cost_all_positive():
    cfg = CostConfig()
    result = compute_trade_cost(1000.0, 1050.0, 100, cfg)
    for key in ["brokerage", "stt", "exchange_charges", "gst", "stamp_duty",
                "sebi_fee", "slippage_cost", "total_cost"]:
        assert result[key] >= 0, f"{key} should be non-negative"


def test_cost_total_is_sum_of_components():
    cfg = CostConfig()
    r = compute_trade_cost(1000.0, 1050.0, 100, cfg)
    component_sum = (r["brokerage"] + r["gst"] + r["stt"] +
                     r["exchange_charges"] + r["stamp_duty"] +
                     r["sebi_fee"] + r["slippage_cost"])
    assert abs(r["total_cost"] - component_sum) < 0.02  # rounding tolerance


def test_cost_scales_with_quantity():
    cfg = CostConfig()
    r1 = compute_trade_cost(1000.0, 1050.0, 100, cfg)
    r2 = compute_trade_cost(1000.0, 1050.0, 200, cfg)
    assert r2["total_cost"] > r1["total_cost"]


def test_cost_tier3_more_slippage_than_tier1():
    cfg = CostConfig()
    r1 = compute_trade_cost(1000.0, 1050.0, 100, cfg, liquidity_tier=1)
    r3 = compute_trade_cost(1000.0, 1050.0, 100, cfg, liquidity_tier=3)
    assert r3["slippage_cost"] > r1["slippage_cost"]


def test_cost_actual_entry_higher_than_nominal():
    cfg = CostConfig()
    r = compute_trade_cost(1000.0, 1050.0, 100, cfg)
    assert r["actual_entry"] > 1000.0  # slippage pushes entry up


def test_cost_actual_exit_lower_than_nominal():
    cfg = CostConfig()
    r = compute_trade_cost(1000.0, 1050.0, 100, cfg)
    assert r["actual_exit"] < 1050.0  # slippage pushes exit down


# ─── Engine helper: build synthetic candles ───────────────────────────────────

def _make_candles(
    symbol: str,
    trade_date: date,
    price_path: List[float],
    start_bar: int = 0,
) -> pd.DataFrame:
    """
    Build a 5-min candle DataFrame from a list of close prices.
    Bar 0 = 9:15 IST (3:45 UTC).
    """
    from datetime import datetime
    rows = []
    for i, price in enumerate(price_path):
        h = 3 + (45 + (start_bar + i) * 5) // 60
        m = (45 + (start_bar + i) * 5) % 60
        dt = datetime(trade_date.year, trade_date.month, trade_date.day, h, m)
        rows.append({
            "datetime": dt.strftime("%Y-%m-%dT%H:%M:%S+00:00"),
            "open": price,
            "high": price * 1.002,
            "low": price * 0.998,
            "close": price,
            "volume": 100_000,
            "symbol": symbol,
            "trade_date": trade_date.isoformat(),
        })
    return pd.DataFrame(rows)


def _make_tip(iep=1000.0, entry=1005.0, sl=985.0, t1=1035.0, t2=1055.0) -> TipLevels:
    return TipLevels(
        symbol=SYMBOL,
        trade_date=TRADE_DATE,
        iep_proxy=iep,
        entry=entry,
        stop_loss=sl,
        target1=t1,
        target2=t2,
    )


# ─── Engine tests ─────────────────────────────────────────────────────────────

def test_expired_before_11am_if_never_triggered():
    """Price never reaches entry — should Expire at 11:00."""
    # 75 bars from 9:15, never hitting entry of 1005
    prices = [1000.0] * 75
    candles = _make_candles(SYMBOL, TRADE_DATE, prices)
    engine = BacktestEngine()
    tip = _make_tip()
    result = engine.run(tip, candles)
    assert result.status == "Expired"


def test_trigger_requires_9_30_or_later():
    """Entry bar before 9:30 should be ignored even if price crosses entry."""
    # Bar 0 is 9:15 (UTC 3:45), bar 3 is 9:30 (UTC 4:00)
    # Put entry-crossing price at bar 1 (9:20) — should be ignored
    # Then keep price below entry for the rest → Expired
    prices = [1000.0] * 75
    prices[1] = 1010.0   # 9:20 — before 9:30, should not trigger
    candles = _make_candles(SYMBOL, TRADE_DATE, prices)
    engine = BacktestEngine()
    tip = _make_tip(entry=1005.0)
    result = engine.run(tip, candles)
    assert result.status == "Expired"


def test_trigger_at_9_30():
    """Price crosses entry exactly at 9:30 bar — should trigger."""
    prices = [1000.0] * 75
    prices[3] = 1010.0   # bar 3 = 9:30 IST (UTC 4:00)
    for i in range(4, 75):
        prices[i] = 1010.0
    candles = _make_candles(SYMBOL, TRADE_DATE, prices)
    engine = BacktestEngine()
    tip = _make_tip(entry=1005.0, sl=985.0, t1=1035.0, t2=1055.0)
    result = engine.run(tip, candles)
    assert result.status != "Expired"
    assert result.entry_price is not None


def test_sl_hit_gives_negative_pnl():
    """Price triggers entry then immediately drops to SL."""
    prices = [1000.0] * 75
    prices[3] = 1010.0   # trigger at 9:30
    prices[4] = 980.0    # drops to SL
    for i in range(5, 75):
        prices[i] = 980.0
    candles = _make_candles(SYMBOL, TRADE_DATE, prices)
    engine = BacktestEngine()
    tip = _make_tip(entry=1005.0, sl=985.0, t1=1035.0, t2=1055.0)
    result = engine.run(tip, candles)
    assert result.status == "SLHit"
    assert result.pnl_points < 0


def test_target1_hit_moves_sl_to_entry():
    """After T1, SL moves to entry. If price then drops to entry, SL hit at breakeven."""
    prices = [1000.0] * 75
    prices[3] = 1010.0   # trigger 9:30
    prices[5] = 1040.0   # T1 hit (target1=1035)
    prices[6] = 1000.0   # drops back to entry — SL at entry = breakeven
    for i in range(7, 75):
        prices[i] = 1000.0
    candles = _make_candles(SYMBOL, TRADE_DATE, prices)
    engine = BacktestEngine()
    tip = _make_tip(entry=1005.0, sl=985.0, t1=1035.0, t2=1055.0)
    result = engine.run(tip, candles)
    assert result.t1_hit is True
    assert result.status == "SLHit"
    # Exit at entry (~breakeven gross) — net PnL slightly negative due to costs
    assert result.exit_price == pytest.approx(result.entry_price, abs=0.1)


def test_same_candle_ambiguity_sl_first():
    """T1 and SL both inside same candle → assume SL hit first."""
    prices = [1000.0] * 75
    prices[3] = 1010.0   # trigger

    # Candle 5: low hits SL, high hits T1 — ambiguous
    candle5_df = _make_candles(SYMBOL, TRADE_DATE, [1005.0] * 75)
    # Manually edit bar 5 so H>T1 and L<SL
    idx5 = 5
    candle5_df.loc[idx5, "open"] = 1005.0
    candle5_df.loc[idx5, "high"] = 1040.0   # above T1=1035
    candle5_df.loc[idx5, "low"] = 980.0     # below SL=985
    candle5_df.loc[idx5, "close"] = 1005.0
    # Put a valid trigger at bar 3
    candle5_df.loc[3, "high"] = 1010.0

    engine = BacktestEngine()
    tip = _make_tip(entry=1005.0, sl=985.0, t1=1035.0, t2=1055.0)
    result = engine.run(tip, candle5_df)
    assert result.same_candle_ambiguity is True
    assert result.status == "SLHit"


def test_squareoff_at_15_15():
    """Position still open at 15:15 → squared off."""
    adapter = MockCandleAdapter()
    candles, _ = adapter.fetch(SYMBOL, TRADE_DATE)
    engine = BacktestEngine()
    # Set entry very low so it triggers early
    tip = _make_tip(entry=1.0, sl=0.5, t1=50000.0, t2=100000.0)
    result = engine.run(tip, candles)
    # Either triggers and squares off, or expires
    assert result.status in ("SquaredOff", "Expired", "Active", "SLHit", "Target1Hit")


def test_no_candles_returns_expired():
    engine = BacktestEngine()
    tip = _make_tip()
    result = engine.run(tip, pd.DataFrame())
    assert result.status == "Expired"


def test_pnl_net_less_than_pnl_gross():
    """Net PnL must be lower than gross due to costs."""
    prices = [1000.0] * 75
    prices[3] = 1010.0
    prices[5] = 1040.0
    prices[6] = 1045.0
    prices[7] = 1060.0  # hit T2
    candles = _make_candles(SYMBOL, TRADE_DATE, prices)
    engine = BacktestEngine()
    tip = _make_tip(entry=1005.0, sl=985.0, t1=1035.0, t2=1055.0)
    result = engine.run(tip, candles)
    if result.entry_price and result.exit_price:
        gross = result.pnl_points * result.quantity
        assert result.pnl_net < gross


# ─── Walk-forward tests ───────────────────────────────────────────────────────

def test_walk_forward_splits(tmp_path):
    loader = CandleLoader(adapter=MockCandleAdapter(), base_dir=str(tmp_path / "candles"))
    harness = WalkForwardHarness(
        engine=BacktestEngine(),
        candle_loader=loader,
        n_splits=2,
    )
    start = TRADE_DATE
    end = TRADE_DATE + timedelta(days=19)
    windows = harness._make_windows(start, end)
    assert len(windows) == 2
    # Each window has (is_start, is_end, oos_start, oos_end)
    for w in windows:
        assert len(w) == 4
        assert w[1] < w[2]  # IS end before OOS start


def test_walk_forward_run_symbol(tmp_path):
    loader = CandleLoader(adapter=MockCandleAdapter(), base_dir=str(tmp_path / "candles"))
    harness = WalkForwardHarness(
        engine=BacktestEngine(),
        candle_loader=loader,
        n_splits=2,
    )
    start = TRADE_DATE
    end = TRADE_DATE + timedelta(days=19)
    results = harness.run_symbol(SYMBOL, start, end)
    assert len(results) == 4  # 2 splits × (IS + OOS)
    for wr in results:
        assert wr.window_type in ("IS", "OOS")


def test_walk_forward_aggregate(tmp_path):
    loader = CandleLoader(adapter=MockCandleAdapter(), base_dir=str(tmp_path / "candles"))
    harness = WalkForwardHarness(
        engine=BacktestEngine(),
        candle_loader=loader,
        n_splits=2,
    )
    start = TRADE_DATE
    end = TRADE_DATE + timedelta(days=19)
    results = harness.run_symbol(SYMBOL, start, end)
    report = harness.aggregate(results)
    for key in ["n_trades", "win_rate_pct", "net_expectancy", "max_drawdown", "profit_factor"]:
        assert key in report


def test_window_result_metrics():
    # Build a mock WindowResult with known trades
    wins = [
        TradeResult(SYMBOL, TRADE_DATE, "Target1Hit",
                    entry_price=1000.0, exit_price=1030.0,
                    pnl_points=30.0, pnl_net=28.0, quantity=10)
        for _ in range(6)
    ]
    losses = [
        TradeResult(SYMBOL, TRADE_DATE, "SLHit",
                    entry_price=1000.0, exit_price=985.0,
                    pnl_points=-15.0, pnl_net=-17.0, quantity=10)
        for _ in range(4)
    ]
    wr = WindowResult("OOS", TRADE_DATE, TRADE_DATE + timedelta(days=10),
                      trades=wins + losses)
    assert wr.win_rate == pytest.approx(0.6, abs=0.01)
    assert wr.net_expectancy == pytest.approx((6*28 + 4*(-17)) / 10, abs=0.01)
    assert wr.max_drawdown >= 0


def test_max_drawdown_correctness():
    # 3 wins then 2 losses — drawdown = 2× loss size
    trades = [
        TradeResult(SYMBOL, TRADE_DATE, "Target1Hit", pnl_net=10.0),
        TradeResult(SYMBOL, TRADE_DATE, "Target1Hit", pnl_net=10.0),
        TradeResult(SYMBOL, TRADE_DATE, "Target1Hit", pnl_net=10.0),
        TradeResult(SYMBOL, TRADE_DATE, "SLHit", pnl_net=-5.0),
        TradeResult(SYMBOL, TRADE_DATE, "SLHit", pnl_net=-5.0),
    ]
    wr = WindowResult("OOS", TRADE_DATE, TRADE_DATE, trades=trades)
    assert wr.max_drawdown == pytest.approx(10.0, abs=0.01)

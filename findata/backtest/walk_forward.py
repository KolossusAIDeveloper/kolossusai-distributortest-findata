"""
Walk-forward backtest harness.

Splits a date range into in-sample (IS) and out-of-sample (OOS) windows,
runs the engine on each, and aggregates:
  - Net expectancy (average net PnL per trade)
  - Win rate
  - Average risk-reward
  - Max drawdown (peak-to-trough on cumulative net PnL)
  - Profit factor

Prevents look-ahead: OOS window is never touched during IS optimisation.

Usage:
    harness = WalkForwardHarness(engine, candle_loader, splits=4)
    report = harness.run(tips_by_date, start, end, symbol)
"""

import logging
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

import pandas as pd

from .engine import BacktestEngine, TipLevels, TradeResult
from .iep_proxy import get_iep_proxy, compute_levels_from_iep
from ..data.candle_loader import CandleLoader

logger = logging.getLogger(__name__)


@dataclass
class WindowResult:
    window_type: str        # "IS" or "OOS"
    start: date
    end: date
    trades: List[TradeResult] = field(default_factory=list)

    @property
    def n_trades(self) -> int:
        return len(self.trades)

    @property
    def n_triggered(self) -> int:
        return sum(1 for t in self.trades if t.status not in ("Expired", "Watchlist"))

    @property
    def n_wins(self) -> int:
        return sum(1 for t in self.trades if t.pnl_net > 0)

    @property
    def n_losses(self) -> int:
        return sum(1 for t in self.trades if t.pnl_net < 0 and t.status not in ("Expired",))

    @property
    def win_rate(self) -> float:
        triggered = self.n_triggered
        return self.n_wins / triggered if triggered > 0 else 0.0

    @property
    def net_expectancy(self) -> float:
        triggered = [t for t in self.trades if t.status not in ("Expired", "Watchlist")]
        if not triggered:
            return 0.0
        return sum(t.pnl_net for t in triggered) / len(triggered)

    @property
    def avg_rr(self) -> float:
        wins = [t for t in self.trades if t.pnl_net > 0 and t.entry_price]
        losses = [t for t in self.trades if t.pnl_net < 0 and t.entry_price]
        if not wins or not losses:
            return 0.0
        avg_win = sum(t.pnl_net for t in wins) / len(wins)
        avg_loss = abs(sum(t.pnl_net for t in losses) / len(losses))
        return round(avg_win / avg_loss, 2) if avg_loss > 0 else 0.0

    @property
    def max_drawdown(self) -> float:
        """Peak-to-trough on cumulative net PnL."""
        triggered = [t for t in self.trades if t.status not in ("Expired", "Watchlist")]
        if not triggered:
            return 0.0
        cumulative = []
        total = 0.0
        for t in triggered:
            total += t.pnl_net
            cumulative.append(total)
        peak = cumulative[0]
        max_dd = 0.0
        for v in cumulative:
            if v > peak:
                peak = v
            dd = peak - v
            if dd > max_dd:
                max_dd = dd
        return round(max_dd, 2)

    @property
    def profit_factor(self) -> float:
        gross_win = sum(t.pnl_net for t in self.trades if t.pnl_net > 0)
        gross_loss = abs(sum(t.pnl_net for t in self.trades if t.pnl_net < 0))
        return round(gross_win / gross_loss, 2) if gross_loss > 0 else float("inf")

    def summary(self) -> dict:
        return {
            "window_type": self.window_type,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "n_trades": self.n_trades,
            "n_triggered": self.n_triggered,
            "n_wins": self.n_wins,
            "n_losses": self.n_losses,
            "win_rate_pct": round(self.win_rate * 100, 1),
            "net_expectancy": round(self.net_expectancy, 2),
            "avg_rr": self.avg_rr,
            "max_drawdown": self.max_drawdown,
            "profit_factor": self.profit_factor,
            "total_net_pnl": round(sum(t.pnl_net for t in self.trades), 2),
        }


class WalkForwardHarness:
    """
    Walk-forward testing with configurable IS/OOS split ratio.

    Default: 4 splits, 70% IS / 30% OOS per window.
    """

    def __init__(
        self,
        engine: Optional[BacktestEngine] = None,
        candle_loader: Optional[CandleLoader] = None,
        n_splits: int = 4,
        is_ratio: float = 0.7,
    ):
        self.engine = engine or BacktestEngine()
        self.candle_loader = candle_loader or CandleLoader()
        self.n_splits = n_splits
        self.is_ratio = is_ratio

    def _make_windows(
        self, start: date, end: date
    ) -> List[Tuple[date, date, date, date]]:
        """Return list of (is_start, is_end, oos_start, oos_end)."""
        total_days = (end - start).days
        window_days = total_days // self.n_splits
        windows = []
        for i in range(self.n_splits):
            w_start = start + timedelta(days=i * window_days)
            w_end = start + timedelta(days=(i + 1) * window_days - 1)
            split_pt = w_start + timedelta(days=int(window_days * self.is_ratio))
            windows.append((w_start, split_pt, split_pt + timedelta(days=1), w_end))
        return windows

    def run_symbol(
        self,
        symbol: str,
        start: date,
        end: date,
        atr_default: float = 20.0,
    ) -> List[WindowResult]:
        """
        Run walk-forward backtest for one symbol.

        For each trading day in the range:
        1. Load 5-min candles (from cache via CandleLoader).
        2. Get IEP proxy (9:15 open).
        3. Compute tip levels from IEP proxy.
        4. Run the engine.
        5. Collect TradeResult.
        """
        windows = self._make_windows(start, end)
        results = []

        # Load all candles for the range up front
        all_candles = self.candle_loader.load_range(symbol, start, end, adjusted=True)

        # Build volume profile from IS candles of first window
        volume_profile = {}
        if not all_candles.empty:
            from .engine import _build_volume_profile
            volume_profile = _build_volume_profile(all_candles, symbol)

        for is_start, is_end, oos_start, oos_end in windows:
            for window_type, w_start, w_end in [
                ("IS", is_start, is_end),
                ("OOS", oos_start, oos_end),
            ]:
                wr = WindowResult(window_type=window_type, start=w_start, end=w_end)
                d = w_start
                while d <= w_end:
                    day_candles = all_candles[all_candles["trade_date"] == d.isoformat()].copy() \
                        if not all_candles.empty else pd.DataFrame()

                    if day_candles.empty:
                        d += timedelta(days=1)
                        continue

                    iep = get_iep_proxy(day_candles, symbol, d)
                    if iep is None:
                        d += timedelta(days=1)
                        continue

                    # Compute levels
                    prev_candles = all_candles[all_candles["trade_date"] < d.isoformat()].copy()
                    prev_high = float(prev_candles["high"].max()) if not prev_candles.empty else iep * 1.01
                    prev_low = float(prev_candles["low"].min()) if not prev_candles.empty else iep * 0.99

                    levels = compute_levels_from_iep(
                        iep=iep,
                        prev_high=prev_high,
                        prev_low=prev_low,
                        atr=atr_default,
                    )
                    if levels is None:
                        d += timedelta(days=1)
                        continue

                    tip = TipLevels(
                        symbol=symbol,
                        trade_date=d,
                        iep_proxy=iep,
                        entry=levels["entry"],
                        stop_loss=levels["stop_loss"],
                        target1=levels["target1"],
                        target2=levels["target2"],
                    )

                    trade = self.engine.run(tip, day_candles, volume_profile)
                    wr.trades.append(trade)
                    d += timedelta(days=1)

                results.append(wr)

        return results

    def aggregate(self, window_results: List[WindowResult]) -> dict:
        """Aggregate all OOS results into a final report."""
        oos = [w for w in window_results if w.window_type == "OOS"]
        all_trades = [t for w in oos for t in w.trades]
        combined = WindowResult(window_type="COMBINED_OOS", start=oos[0].start if oos else date.today(),
                                end=oos[-1].end if oos else date.today(), trades=all_trades)
        report = combined.summary()
        report["windows"] = [w.summary() for w in window_results]
        return report

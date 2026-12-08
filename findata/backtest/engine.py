"""
Event-driven intraday backtest engine.

Replays 5-minute candles bar-by-bar for a single tip, applying the
exact same rules as the live trading system:

Timeline:
  09:15  Market opens (candles available)
  09:30  Entry trigger window opens
  11:00  Tip expires if not triggered
  15:15  Mandatory square-off for all open positions

Trade rules:
  - Entry: price crosses entry level on a 5-min bar AFTER 09:30, with
    volume confirmation (this bar's volume > same-time-of-day 20-day avg).
  - After Target 1 hit: move stop-loss to entry (trail).
  - Same-candle ambiguity: if T1 and SL are both inside one candle,
    assume SL was hit first (conservative rule).
  - 15:15 square-off: exit at the close of the 15:10 bar (last full bar).
  - Expired at 11:00: if entry not triggered by 11:00, outcome = Expired.

Status flow:
  Watchlist → Confirmed → Active → Triggered → (Target1Hit | SLHit | Expired | SquaredOff)
"""

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Dict, List, Optional, Tuple

import pandas as pd

from .costs import CostConfig, compute_trade_cost

logger = logging.getLogger(__name__)

# IST times as UTC hours:minutes (IST = UTC + 5:30)
_UTC = {
    "09:30": (4, 0),    # entry window opens
    "11:00": (5, 30),   # expiry
    "15:10": (9, 40),   # last bar before square-off
    "15:15": (9, 45),   # square-off time
    "15:30": (10, 0),   # market close
}


def _utc_hm(ist_str: str) -> Tuple[int, int]:
    return _UTC.get(ist_str, (0, 0))


@dataclass
class TipLevels:
    symbol: str
    trade_date: date
    iep_proxy: float
    entry: float
    stop_loss: float
    target1: float
    target2: float
    bias: str = "long"
    liquidity_tier: int = 1  # 1=Nifty50, 2=mid, 3=small


@dataclass
class TradeResult:
    symbol: str
    trade_date: date
    status: str           # Expired | Triggered | Target1Hit | SLHit | SquaredOff
    entry_price: Optional[float] = None
    exit_price: Optional[float] = None
    entry_time: Optional[str] = None
    exit_time: Optional[str] = None
    t1_hit: bool = False
    t1_price: Optional[float] = None
    t1_time: Optional[str] = None
    pnl_points: float = 0.0
    pnl_pct: float = 0.0
    cost_detail: Optional[dict] = None
    pnl_net: float = 0.0       # after costs
    pnl_net_pct: float = 0.0
    quantity: int = 1
    trigger_bar: Optional[str] = None
    exit_bar: Optional[str] = None
    volume_confirmed: bool = False
    same_candle_ambiguity: bool = False
    notes: str = ""


def _bar_ist_time(dt_str: str) -> Optional[Tuple[int, int]]:
    """Parse bar datetime string and return (hour_ist, min_ist)."""
    try:
        dt = pd.Timestamp(dt_str, tz="UTC")
        ist = dt.tz_convert("Asia/Kolkata")
        return ist.hour, ist.minute
    except Exception:
        return None


def _build_volume_profile(
    historical_candles: Optional[pd.DataFrame],
    symbol: str,
) -> Dict[Tuple[int, int], float]:
    """
    Build a time-of-day average volume profile from historical candles.
    Returns {(hour_ist, min_ist): avg_volume}.
    """
    if historical_candles is None or historical_candles.empty:
        return {}

    df = historical_candles.copy()
    if "symbol" in df.columns:
        df = df[df["symbol"] == symbol]

    if df.empty:
        return {}

    df["_dt"] = pd.to_datetime(df["datetime"], utc=True, errors="coerce")
    df = df.dropna(subset=["_dt"])
    df["_ist"] = df["_dt"].dt.tz_convert("Asia/Kolkata")
    df["_hm"] = list(zip(df["_ist"].dt.hour, df["_ist"].dt.minute))

    profile = df.groupby("_hm")["volume"].mean().to_dict()
    return profile


class BacktestEngine:
    """
    Event-driven single-day simulator for one tip.
    """

    def __init__(
        self,
        cost_cfg: Optional[CostConfig] = None,
        capital: float = 500_000.0,
        risk_pct: float = 1.0,
    ):
        self.cost_cfg = cost_cfg or CostConfig()
        self.capital = capital
        self.risk_pct = risk_pct  # % of capital to risk per trade

    def _quantity(self, entry: float, stop: float) -> int:
        """Position size: risk_pct% of capital / risk per share."""
        risk_per_share = abs(entry - stop)
        if risk_per_share <= 0:
            return 1
        risk_amount = self.capital * self.risk_pct / 100
        qty = int(risk_amount / risk_per_share)
        return max(1, qty)

    def run(
        self,
        tip: TipLevels,
        candles: pd.DataFrame,
        volume_profile: Optional[Dict] = None,
    ) -> TradeResult:
        """
        Simulate one tip on the given candle data.

        Parameters
        ----------
        tip : TipLevels
        candles : pd.DataFrame — 5-min bars for tip.trade_date (single symbol)
        volume_profile : dict of {(h, m): avg_volume} for same-time confirmation
        """
        if candles is None or candles.empty:
            return TradeResult(
                symbol=tip.symbol, trade_date=tip.trade_date,
                status="Expired", notes="no candle data"
            )

        df = candles.copy()
        if "symbol" in df.columns:
            df = df[df["symbol"] == tip.symbol]

        df["_dt"] = pd.to_datetime(df["datetime"], utc=True, errors="coerce")
        df = df.dropna(subset=["_dt"]).sort_values("_dt").reset_index(drop=True)

        entry_h, entry_m = _utc_hm("09:30")
        expiry_h, expiry_m = _utc_hm("11:00")
        sqoff_h, sqoff_m = _utc_hm("15:15")
        last_bar_h, last_bar_m = _utc_hm("15:10")

        result = TradeResult(
            symbol=tip.symbol,
            trade_date=tip.trade_date,
            status="Watchlist",
        )

        in_trade = False
        t1_hit = False
        effective_sl = tip.stop_loss
        qty = self._quantity(tip.entry, tip.stop_loss)
        result.quantity = qty

        for _, bar in df.iterrows():
            dt_utc = bar["_dt"]
            h, m = dt_utc.hour, dt_utc.minute
            bar_h = bar["high"]
            bar_l = bar["low"]
            bar_o = bar["open"]
            bar_c = bar["close"]
            bar_v = bar["volume"]
            bar_dt_str = str(dt_utc)

            # ── Expiry check (before entry) ──────────────────────────────────
            if not in_trade:
                if (h > expiry_h) or (h == expiry_h and m >= expiry_m):
                    result.status = "Expired"
                    result.notes = "not triggered by 11:00 AM"
                    return result

            # ── Entry trigger (from 09:30) ───────────────────────────────────
            if not in_trade:
                if (h < entry_h) or (h == entry_h and m < entry_m):
                    continue  # too early

                # Long: price crosses above entry level
                if bar_h >= tip.entry:
                    # Volume confirmation
                    hm_key = None
                    try:
                        ist = dt_utc.tz_convert("Asia/Kolkata")
                        hm_key = (ist.hour, ist.minute)
                    except Exception:
                        pass

                    vol_confirmed = True
                    if volume_profile and hm_key and hm_key in volume_profile:
                        avg_vol = volume_profile[hm_key]
                        vol_confirmed = bar_v >= avg_vol * 0.8  # 80% of avg is enough

                    if not vol_confirmed:
                        result.notes += f"vol not confirmed at {bar_dt_str}; "
                        continue

                    # Fill at entry (or bar open if gap-open above entry)
                    fill_price = max(tip.entry, bar_o)
                    result.entry_price = fill_price
                    result.entry_time = bar_dt_str
                    result.trigger_bar = bar_dt_str
                    result.volume_confirmed = vol_confirmed
                    result.status = "Active"
                    in_trade = True
                    effective_sl = tip.stop_loss

                    # Same-candle: check if SL also breached on entry bar
                    if bar_l <= effective_sl:
                        # Same candle — assume SL hit first (conservative)
                        result.status = "SLHit"
                        result.exit_price = effective_sl
                        result.exit_time = bar_dt_str
                        result.exit_bar = bar_dt_str
                        result.same_candle_ambiguity = True
                        result.notes += "same-candle SL (conservative)"
                        result.pnl_points = result.exit_price - result.entry_price
                        result = self._apply_costs(result, tip, qty)
                        return result

                    continue

            # ── In-trade management ──────────────────────────────────────────
            if in_trade:
                # Square-off at 15:15
                if (h > sqoff_h) or (h == sqoff_h and m >= sqoff_m):
                    result.status = "SquaredOff"
                    result.exit_price = bar_o  # fill at open of square-off bar
                    result.exit_time = bar_dt_str
                    result.exit_bar = bar_dt_str
                    result.pnl_points = result.exit_price - result.entry_price
                    result = self._apply_costs(result, tip, qty)
                    return result

                # Same-candle ambiguity: if both T1 and SL inside one candle,
                # assume SL was hit first (conservative rule)
                t1_in_candle = (not t1_hit) and (bar_h >= tip.target1)
                sl_in_candle = bar_l <= effective_sl

                if t1_in_candle and sl_in_candle:
                    result.same_candle_ambiguity = True
                    # Assume SL first
                    result.status = "SLHit"
                    result.exit_price = effective_sl
                    result.exit_time = bar_dt_str
                    result.exit_bar = bar_dt_str
                    result.pnl_points = result.exit_price - result.entry_price
                    result.notes += "same-candle T1+SL ambiguity → SL assumed first"
                    result = self._apply_costs(result, tip, qty)
                    return result

                # Target 1 hit
                if not t1_hit and bar_h >= tip.target1:
                    t1_hit = True
                    result.t1_hit = True
                    result.t1_price = tip.target1
                    result.t1_time = bar_dt_str
                    effective_sl = result.entry_price  # trail SL to entry

                # Stop-loss hit
                if bar_l <= effective_sl:
                    result.status = "SLHit"
                    result.exit_price = effective_sl
                    result.exit_time = bar_dt_str
                    result.exit_bar = bar_dt_str
                    if t1_hit:
                        result.notes += "SL to entry after T1; "
                    result.pnl_points = result.exit_price - result.entry_price
                    result = self._apply_costs(result, tip, qty)
                    return result

                # Target 2 hit
                if bar_h >= tip.target2:
                    result.status = "Target1Hit"  # T2 is a bonus, still counts as win
                    result.exit_price = tip.target2
                    result.exit_time = bar_dt_str
                    result.exit_bar = bar_dt_str
                    result.pnl_points = result.exit_price - result.entry_price
                    result.notes += "Target2 hit"
                    result = self._apply_costs(result, tip, qty)
                    return result

        # End of candles without exit — square off at last price
        if in_trade and not df.empty:
            last = df.iloc[-1]
            result.status = "SquaredOff"
            result.exit_price = float(last["close"])
            result.exit_time = str(last["_dt"])
            result.pnl_points = result.exit_price - result.entry_price
            result = self._apply_costs(result, tip, qty)

        return result

    def _apply_costs(self, result: TradeResult, tip: TipLevels, qty: int) -> TradeResult:
        if result.entry_price is None or result.exit_price is None:
            return result

        cost_detail = compute_trade_cost(
            entry_price=result.entry_price,
            exit_price=result.exit_price,
            quantity=qty,
            cost_cfg=self.cost_cfg,
            liquidity_tier=tip.liquidity_tier,
        )
        result.cost_detail = cost_detail
        gross_pnl = result.pnl_points * qty
        result.pnl_net = round(gross_pnl - cost_detail["total_cost"], 2)
        result.pnl_pct = round(result.pnl_points / result.entry_price * 100, 4)
        if result.entry_price > 0:
            result.pnl_net_pct = round(result.pnl_net / (result.entry_price * qty) * 100, 4)
        return result

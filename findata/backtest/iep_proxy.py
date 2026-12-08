"""
IEP Proxy — historical pre-open Indicative Equilibrium Price substitute.

Limitation (documented):
  Real pre-open IEP files from NSE are hard to source historically.
  For backtests, the 9:15 AM candle's OPEN price is used as the IEP proxy.

  This is a known approximation. In practice:
  - Stocks that opened with a large auction imbalance may have IEP ≠ open.
  - During shadow mornings, we record BOTH the live IEP and the 9:15 open
    to measure the gap and validate this assumption.

  In live mode (Phase 5+), always use the actual final pre-open IEP from the
  broker feed, never this proxy.
"""

from datetime import date, time as dtime
from typing import Optional

import pandas as pd

# 9:15 AM IST = 03:45 UTC
MARKET_OPEN_IST = "09:15"
MARKET_OPEN_UTC = "03:45"


def get_iep_proxy(
    candles: pd.DataFrame,
    symbol: str,
    trade_date: date,
) -> Optional[float]:
    """
    Return the 9:15 AM candle open as the IEP proxy.

    Parameters
    ----------
    candles : pd.DataFrame
        5-min candle data for the symbol on trade_date.
        Must have columns: datetime (str ISO), open, symbol, trade_date.
    symbol : str
        Stock symbol (used for filtering if candles contains multiple symbols).
    trade_date : date
        The trading day.

    Returns
    -------
    float or None
        The open price of the first bar at or after 9:15 AM IST (03:45 UTC).
        None if no candles are available.
    """
    if candles is None or candles.empty:
        return None

    df = candles.copy()
    if "symbol" in df.columns:
        df = df[df["symbol"] == symbol]

    if df.empty:
        return None

    # Parse datetime — handle both tz-aware and naive strings
    df["_dt"] = pd.to_datetime(df["datetime"], utc=True, errors="coerce")
    df = df.dropna(subset=["_dt"])
    df = df.sort_values("_dt")

    # Find the first bar at or after 9:15 IST (3:45 UTC)
    target_utc_hour, target_utc_min = 3, 45
    open_bars = df[
        (df["_dt"].dt.hour > target_utc_hour) |
        ((df["_dt"].dt.hour == target_utc_hour) & (df["_dt"].dt.minute >= target_utc_min))
    ]

    if open_bars.empty:
        return None

    return float(open_bars.iloc[0]["open"])


def compute_levels_from_iep(
    iep: float,
    prev_high: float,
    prev_low: float,
    atr: float,
    bias: str = "long",
    rr_min: float = 2.0,
) -> Optional[dict]:
    """
    Deterministic level calculation from IEP (mirrors Stage 2 live logic).

    Entry  : above previous-day high or R1 (IEP + small buffer)
    Stop   : below pivot or 0.5–1× ATR below IEP
    Target1: 1.5× risk
    Target2: 2.5× risk

    Returns None if risk-reward < rr_min.
    """
    if bias != "long":
        return None  # Phase 1 is long-only

    # Entry: IEP + 0.1% buffer (round up to avoid chasing)
    entry = round(iep * 1.001, 2)

    # Stop: 0.75× ATR below IEP, but at least 0.5% below entry
    sl_atr = round(iep - 0.75 * atr, 2)
    sl_min = round(entry * 0.995, 2)
    stop = min(sl_atr, sl_min)

    risk = entry - stop
    if risk <= 0:
        return None

    t1 = round(entry + 1.5 * risk, 2)
    t2 = round(entry + 2.5 * risk, 2)

    rr = (t2 - entry) / risk   # check against T2 (the full 2.5× target)
    if rr < rr_min:
        return None

    return {
        "iep_proxy": iep,
        "entry": entry,
        "stop_loss": stop,
        "target1": t1,
        "target2": t2,
        "risk": round(risk, 2),
        "rr_t1": round((t1 - entry) / risk, 2),
        "rr_t2": round((t2 - entry) / risk, 2),
    }

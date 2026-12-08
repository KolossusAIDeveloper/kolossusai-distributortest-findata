"""
Technical scoring module — 30% weight in the composite score.

Inputs (from data["bhavcopy_history"]):
  DataFrame with columns: SYMBOL, OPEN, HIGH, LOW, CLOSE, VOLUME,
  DELIVERY_QTY, DELIVERY_PCT, TRADE_DATE (sorted oldest→newest).

Signals and their contribution to the [-1, +1] score:
  1. Pivot position        : where today's close sits vs classic pivot levels
  2. ATR momentum          : (close - prev_close) / ATR — normalised move
  3. Volume ratio          : today volume vs 20-day average
  4. Delivery ratio        : today delivery % vs 20-day average delivery %
  5. Close position        : close position within day's high-low range
  6. Trend filter          : 50-day SMA check (hard veto on -1 for downtrend)
"""

from typing import Optional, Tuple

import numpy as np
import pandas as pd

from .base import BaseScoringModule

# Minimum rows needed for each sub-signal
_MIN_ROWS_PIVOT = 2        # need yesterday OHLC
_MIN_ROWS_ATR = 15         # 14-period ATR needs 15 rows
_MIN_ROWS_VOL = 21         # 20-day average needs 21 rows
_MIN_ROWS_TREND = 51       # 50-day SMA needs 51 rows


def classic_pivots(high: float, low: float, close: float) -> dict:
    """Standard floor-trader pivot levels from previous session's H/L/C."""
    P = (high + low + close) / 3
    R1 = 2 * P - low
    S1 = 2 * P - high
    R2 = P + (high - low)
    S2 = P - (high - low)
    R3 = high + 2 * (P - low)
    S3 = low - 2 * (high - P)
    return {"P": P, "R1": R1, "R2": R2, "R3": R3, "S1": S1, "S2": S2, "S3": S3}


def camarilla_pivots(high: float, low: float, close: float) -> dict:
    """Camarilla pivot levels (H3/H4 act as resistance, L3/L4 as support)."""
    rng = high - low
    H4 = close + rng * 1.1 / 2
    H3 = close + rng * 1.1 / 4
    H2 = close + rng * 1.1 / 6
    H1 = close + rng * 1.1 / 12
    L1 = close - rng * 1.1 / 12
    L2 = close - rng * 1.1 / 6
    L3 = close - rng * 1.1 / 4
    L4 = close - rng * 1.1 / 2
    return {"H4": H4, "H3": H3, "H2": H2, "H1": H1,
            "L1": L1, "L2": L2, "L3": L3, "L4": L4}


def atr(df: pd.DataFrame, period: int = 14) -> float:
    """Average True Range over `period` bars using the last N+1 rows."""
    closes = df["CLOSE"].values
    highs = df["HIGH"].values
    lows = df["LOW"].values
    trs = []
    for i in range(1, len(closes)):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
        trs.append(tr)
    return float(np.mean(trs[-period:]))


def sma(series: pd.Series, period: int) -> float:
    return float(series.iloc[-period:].mean())


class TechnicalModule(BaseScoringModule):
    """
    Scores a stock on purely technical/price-action criteria.
    Returns score in [-1, +1] and a detail dict for the UI and audit log.
    """

    def score(self, symbol: str, data: dict) -> Tuple[Optional[float], dict]:
        df = data.get("bhavcopy_history")
        if df is None or df.empty:
            return None, {"error": "no bhavcopy history"}

        # Filter to this symbol and sort by date
        sym_df = df[df["SYMBOL"] == symbol].copy()
        sym_df = sym_df.sort_values("TRADE_DATE").reset_index(drop=True)

        if len(sym_df) < _MIN_ROWS_PIVOT:
            return None, {"error": f"insufficient rows: {len(sym_df)}"}

        today = sym_df.iloc[-1]
        prev = sym_df.iloc[-2]

        # ── 1. Classic & Camarilla pivots ───────────────────────────────────
        cpivots = classic_pivots(prev["HIGH"], prev["LOW"], prev["CLOSE"])
        cam = camarilla_pivots(prev["HIGH"], prev["LOW"], prev["CLOSE"])
        P = cpivots["P"]
        close = today["CLOSE"]
        price_range = cpivots["R2"] - cpivots["S2"] if cpivots["R2"] != cpivots["S2"] else 1.0
        pivot_score = self.clamp((close - P) / price_range * 2)

        # ── 2. ATR momentum ─────────────────────────────────────────────────
        atr_val = None
        atr_score = 0.0
        if len(sym_df) >= _MIN_ROWS_ATR:
            atr_val = atr(sym_df.tail(_MIN_ROWS_ATR + 1))
            if atr_val > 0:
                move = close - prev["CLOSE"]
                atr_score = self.clamp(move / atr_val)  # +1 = up 1 ATR, -1 = down 1 ATR

        # ── 3. Volume ratio ─────────────────────────────────────────────────
        vol_ratio = None
        vol_score = 0.0
        if len(sym_df) >= _MIN_ROWS_VOL:
            avg_vol = sym_df["VOLUME"].iloc[-21:-1].mean()
            if avg_vol > 0:
                vol_ratio = today["VOLUME"] / avg_vol
                # Above 1.5x average is bullish, below 0.5x is bearish
                vol_score = self.clamp((vol_ratio - 1.0) / 1.5)

        # ── 4. Delivery ratio ───────────────────────────────────────────────
        delivery_ratio = None
        delivery_score = 0.0
        if len(sym_df) >= _MIN_ROWS_VOL and "DELIVERY_PCT" in sym_df.columns:
            avg_del = sym_df["DELIVERY_PCT"].iloc[-21:-1].mean()
            if avg_del > 0:
                delivery_ratio = today["DELIVERY_PCT"] / avg_del
                delivery_score = self.clamp((delivery_ratio - 1.0) / 1.0)

        # ── 5. Close position in day's range ────────────────────────────────
        day_range = today["HIGH"] - today["LOW"]
        close_pos = None
        close_pos_score = 0.0
        if day_range > 0:
            close_pos = (close - today["LOW"]) / day_range  # 0=at low, 1=at high
            close_pos_score = self.clamp(close_pos * 2 - 1)   # maps [0,1] → [-1,+1]

        # ── 6. Higher-timeframe trend (50-day SMA) ───────────────────────────
        trend_direction = "neutral"
        trend_veto = False
        sma50 = None
        if len(sym_df) >= _MIN_ROWS_TREND:
            sma50 = sma(sym_df["CLOSE"], 50)
            if close < sma50 * 0.98:  # more than 2% below SMA50 = clear downtrend
                trend_direction = "downtrend"
                trend_veto = True
            elif close > sma50 * 1.02:
                trend_direction = "uptrend"
            else:
                trend_direction = "neutral"

        # ── Composite technical score ────────────────────────────────────────
        # Weights within the technical module
        weights = {
            "pivot": 0.25,
            "atr_momentum": 0.25,
            "volume": 0.20,
            "delivery": 0.15,
            "close_pos": 0.15,
        }
        raw = (
            pivot_score * weights["pivot"] +
            atr_score * weights["atr_momentum"] +
            vol_score * weights["volume"] +
            delivery_score * weights["delivery"] +
            close_pos_score * weights["close_pos"]
        )
        tech_score = self.clamp(raw)

        # Hard veto: clear downtrend forces score to negative territory
        if trend_veto:
            tech_score = min(tech_score, -0.3)

        detail = {
            # Pivot levels
            "pivot_P": round(P, 2),
            "pivot_R1": round(cpivots["R1"], 2),
            "pivot_R2": round(cpivots["R2"], 2),
            "pivot_S1": round(cpivots["S1"], 2),
            "pivot_S2": round(cpivots["S2"], 2),
            "cam_H3": round(cam["H3"], 2),
            "cam_H4": round(cam["H4"], 2),
            "cam_L3": round(cam["L3"], 2),
            "cam_L4": round(cam["L4"], 2),
            # ATR
            "atr_14": round(atr_val, 2) if atr_val else None,
            "atr_score": round(atr_score, 3),
            # Volume
            "volume_today": int(today["VOLUME"]),
            "volume_ratio": round(vol_ratio, 2) if vol_ratio else None,
            "vol_score": round(vol_score, 3),
            # Delivery
            "delivery_pct_today": round(today["DELIVERY_PCT"], 2) if "DELIVERY_PCT" in today else None,
            "delivery_ratio": round(delivery_ratio, 2) if delivery_ratio else None,
            "delivery_score": round(delivery_score, 3),
            # Close position
            "close": round(close, 2),
            "day_high": round(today["HIGH"], 2),
            "day_low": round(today["LOW"], 2),
            "close_position_pct": round(close_pos * 100, 1) if close_pos is not None else None,
            "close_pos_score": round(close_pos_score, 3),
            # Trend
            "sma_50": round(sma50, 2) if sma50 else None,
            "trend_direction": trend_direction,
            "trend_veto": trend_veto,
            # Sub-scores
            "pivot_score": round(pivot_score, 3),
            "final_score": round(tech_score, 3),
        }
        return round(tech_score, 4), detail

"""
Derivatives scoring module — 25% weight in the composite score.

Signals:
  1. OI buildup/unwinding (stock level, futures):
       price↑ + OI↑  → Long Buildup    (bullish, +)
       price↓ + OI↑  → Short Buildup   (bearish, −)
       price↑ + OI↓  → Short Covering  (mildly bullish, +)
       price↓ + OI↓  → Long Unwinding  (mildly bearish, −)
  2. Index Put/Call Ratio (PCR) — from participant_oi totals
  3. FII futures net position (long/short ratio from participant_oi)
  4. F&O ban filter — returns None (stock excluded from tips) if banned

Score range: [-1, +1] or None if banned/data unavailable.
"""

from typing import Optional, Tuple

import numpy as np
import pandas as pd

from .base import BaseScoringModule

# OI signal labels for the UI
OI_SIGNALS = {
    "long_buildup": "Long Buildup",
    "short_buildup": "Short Buildup",
    "short_covering": "Short Covering",
    "long_unwinding": "Long Unwinding",
    "flat": "Flat / No Signal",
}

# Score contribution per OI signal
OI_SIGNAL_SCORES = {
    "long_buildup": 1.0,
    "short_covering": 0.5,
    "flat": 0.0,
    "long_unwinding": -0.5,
    "short_buildup": -1.0,
}

# PCR interpretation thresholds
PCR_BULLISH = 1.3   # high put buying → market oversold → bullish contrarian
PCR_BEARISH = 0.7   # high call buying → market overbought → bearish contrarian


def classify_oi_signal(price_chg_pct: float, oi_chg_pct: float) -> str:
    """
    Classify OI buildup/unwinding from percentage changes.
    Small moves (< 0.3%) are treated as flat to avoid noise.
    """
    price_up = price_chg_pct > 0.3
    price_dn = price_chg_pct < -0.3
    oi_up = oi_chg_pct > 1.0
    oi_dn = oi_chg_pct < -1.0

    if price_up and oi_up:
        return "long_buildup"
    elif price_dn and oi_up:
        return "short_buildup"
    elif price_up and oi_dn:
        return "short_covering"
    elif price_dn and oi_dn:
        return "long_unwinding"
    return "flat"


class DerivativesModule(BaseScoringModule):
    """
    Scores a stock on derivatives/FII positioning signals.
    Returns None for F&O banned stocks (hard exclusion).
    """

    def score(self, symbol: str, data: dict) -> Tuple[Optional[float], dict]:
        ban_list = data.get("ban_list", [])
        if symbol in ban_list:
            return None, {"reason": "F&O ban", "oi_signal": "BANNED", "banned": True}

        fo_df = data.get("fo_bhavcopy")
        participant_oi = data.get("participant_oi")
        bhavcopy_history = data.get("bhavcopy_history")

        # ── 1. Stock-level OI signal ─────────────────────────────────────────
        oi_signal = "flat"
        oi_score = 0.0
        oi_detail: dict = {}

        if fo_df is not None and not fo_df.empty:
            sym_fo = fo_df[fo_df["SYMBOL"] == symbol]
            # Aggregate across all expiries for this symbol
            if not sym_fo.empty:
                total_oi = sym_fo["OPEN_INT"].sum()
                total_prev_oi = sym_fo["PREV_OI"].sum()
                total_chg_oi = sym_fo["CHG_IN_OI"].sum()

                # Price change from bhavcopy history
                price_chg_pct = 0.0
                if bhavcopy_history is not None and not bhavcopy_history.empty:
                    sym_bh = bhavcopy_history[bhavcopy_history["SYMBOL"] == symbol]
                    if len(sym_bh) >= 2:
                        sym_bh = sym_bh.sort_values("TRADE_DATE")
                        today_close = sym_bh.iloc[-1]["CLOSE"]
                        prev_close = sym_bh.iloc[-2]["CLOSE"]
                        if prev_close > 0:
                            price_chg_pct = (today_close - prev_close) / prev_close * 100

                oi_chg_pct = (total_chg_oi / total_prev_oi * 100) if total_prev_oi > 0 else 0.0
                oi_signal = classify_oi_signal(price_chg_pct, oi_chg_pct)
                oi_score = OI_SIGNAL_SCORES[oi_signal]
                oi_detail = {
                    "total_oi": int(total_oi),
                    "prev_oi": int(total_prev_oi),
                    "oi_change": int(total_chg_oi),
                    "oi_chg_pct": round(oi_chg_pct, 2),
                    "price_chg_pct": round(price_chg_pct, 2),
                    "oi_signal": OI_SIGNALS[oi_signal],
                }
            else:
                oi_detail = {"note": "symbol not in F&O universe for today"}
        else:
            oi_detail = {"note": "no F&O bhavcopy available"}

        # ── 2. Index PCR (from participant OI totals as proxy) ───────────────
        pcr_score = 0.0
        pcr_val = None
        pcr_detail: dict = {}

        if participant_oi is not None and not participant_oi.empty:
            # Use FII long/short from participant OI as PCR proxy
            fii_row = participant_oi[participant_oi["PARTICIPANT"] == "FII"]
            if not fii_row.empty:
                long_oi = fii_row.iloc[0]["LONG_OI"]
                short_oi = fii_row.iloc[0]["SHORT_OI"]
                total = long_oi + short_oi
                # PCR proxy: short_oi / long_oi (higher = more bearish bets = contrarian bullish)
                if long_oi > 0:
                    pcr_val = round(short_oi / long_oi, 3)
                    # Map PCR to score: PCR > 1.3 → bullish (+), PCR < 0.7 → bearish (−)
                    if pcr_val >= PCR_BULLISH:
                        pcr_score = min(1.0, (pcr_val - 1.0) / 0.5)
                    elif pcr_val <= PCR_BEARISH:
                        pcr_score = max(-1.0, (pcr_val - 1.0) / 0.3)
                    else:
                        pcr_score = (pcr_val - 1.0) / 0.3

                    pcr_score = self.clamp(pcr_score)
                    fii_ls_ratio = round(long_oi / short_oi, 3) if short_oi > 0 else None
                    pcr_detail = {
                        "pcr_proxy": pcr_val,
                        "fii_long_oi": int(long_oi),
                        "fii_short_oi": int(short_oi),
                        "fii_ls_ratio": fii_ls_ratio,
                        "pcr_signal": (
                            "Bullish (high PCR)" if pcr_val >= PCR_BULLISH
                            else "Bearish (low PCR)" if pcr_val <= PCR_BEARISH
                            else "Neutral"
                        ),
                    }
        else:
            pcr_detail = {"note": "no participant OI available"}

        # ── 3. FII futures net position ──────────────────────────────────────
        fii_futures_score = 0.0
        fii_net_detail: dict = {}

        if participant_oi is not None and not participant_oi.empty:
            fii_row = participant_oi[participant_oi["PARTICIPANT"] == "FII"]
            if not fii_row.empty:
                net_oi = fii_row.iloc[0]["NET_OI"]
                total_oi_market = participant_oi["LONG_OI"].sum() + participant_oi["SHORT_OI"].sum()
                if total_oi_market > 0:
                    # Normalise net position as fraction of total market OI
                    fii_futures_score = self.clamp(net_oi / (total_oi_market * 0.1))
                fii_net_detail = {
                    "fii_net_oi": int(net_oi),
                    "fii_futures_score": round(fii_futures_score, 3),
                    "market_direction": "Bullish" if net_oi > 0 else "Bearish" if net_oi < 0 else "Neutral",
                }

        # ── Composite derivatives score ──────────────────────────────────────
        weights = {
            "oi_signal": 0.50,
            "pcr": 0.30,
            "fii_futures": 0.20,
        }
        deriv_score = self.clamp(
            oi_score * weights["oi_signal"] +
            pcr_score * weights["pcr"] +
            fii_futures_score * weights["fii_futures"]
        )

        detail = {
            "banned": False,
            "oi_signal": OI_SIGNALS[oi_signal],
            "oi_score": round(oi_score, 3),
            **oi_detail,
            "pcr_score": round(pcr_score, 3),
            **pcr_detail,
            "fii_futures_score": round(fii_futures_score, 3),
            **fii_net_detail,
            "final_score": round(deriv_score, 3),
        }
        return round(deriv_score, 4), detail

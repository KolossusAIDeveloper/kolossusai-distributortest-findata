"""
Stage 2 Publisher — ~9:09–9:11 AM IST.

AUTO-PUBLISHES locked levels from the final NSE pre-open IEP.
Deterministic confirm-or-cancel logic only — cannot add stocks.
Emergency Cancel: per-tip and day-level kill switch.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

LOCKED_TIPS_KEY = "locked_tips"
STAGE2_STATUS_KEY = "stage2_status"
KILL_SWITCH_KEY = "day_kill_switch"

# IEP gap thresholds
MAX_IEP_GAP_VS_REWARD_PCT = 0.5   # cancel if IEP gap used up >50% of planned reward
MAX_ADVERSE_GAP_PCT = 2.0          # cancel if IEP gaps against bias by >2%
MIN_RISK_REWARD = 1.5              # reject tips below 1:1.5 R:R (T1 at 1.5x risk)


def _make_level(
    iep: float,
    atr: float,
    pivot: float,
    r1: float,
    r2: float,
    s1: float,
    bias: str,
) -> Optional[Dict[str, float]]:
    """
    Deterministic level computation from IEP.
    Entry above prev-day high or R1; SL below pivot or 0.5–1 ATR; T1/T2 at R1/R2 or 1.5x/2.5x risk.
    Returns None if R:R < MIN_RISK_REWARD.
    """
    if iep <= 0 or atr <= 0:
        return None

    if bias == "Bullish":
        entry = max(iep * 1.0015, r1)          # entry slightly above IEP or R1
        sl = max(iep - atr * 0.75, s1)         # SL below pivot or 0.75 ATR
        risk = entry - sl
        if risk <= 0:
            return None
        t1 = entry + risk * 1.5
        t2 = entry + risk * 2.5
    else:
        return None  # Long-only in v1

    rr = (t1 - entry) / risk if risk > 0 else 0
    if rr < MIN_RISK_REWARD:
        return None

    return {
        "entry": round(entry, 2),
        "stop_loss": round(sl, 2),
        "target1": round(t1, 2),
        "target2": round(t2, 2),
        "risk_pts": round(risk, 2),
        "rr_ratio": round(rr, 2),
    }


class Stage2Publisher:
    """
    Stage 2: reads final IEP, validates, computes/locks levels for approved watchlist stocks.

    Only stocks approved in Stage 1 are eligible.
    Can ONLY confirm or cancel — never add stocks.
    """

    def __init__(self, store, broker_adapter=None):
        self.store = store
        self.broker = broker_adapter

    # ── Main auto-publish ─────────────────────────────────────────────────

    def run_auto_publish(
        self,
        trade_date: date,
        iep_data: Optional[Dict[str, float]] = None,
    ) -> Dict[str, Any]:
        """
        Called at ~9:09 AM. Reads watchlist, fetches IEP, locks levels.
        iep_data: {symbol: iep_price} — if None, tries broker adapter.
        Returns summary of confirmed/cancelled tips.
        """
        state = self.store.read_state(trade_date)

        # Day kill switch
        if state.get(KILL_SWITCH_KEY):
            logger.warning("Stage 2: day kill switch is active — skipping auto-publish")
            return {"confirmed": [], "cancelled": [], "reason": "day_kill_switch_active"}

        watchlist = state.get("watchlist", [])
        if not watchlist:
            logger.warning("Stage 2: no approved watchlist for %s", trade_date)
            self.store.append_audit({
                "event": "stage2_no_watchlist",
                "trade_date": trade_date.isoformat(),
            })
            return {"confirmed": [], "cancelled": [], "reason": "no_watchlist"}

        # Fetch IEP data
        if iep_data is None:
            iep_data = self._fetch_iep(trade_date, [w["symbol"] for w in watchlist])

        confirmed = []
        cancelled = []

        for tip in watchlist:
            symbol = tip["symbol"]
            if tip.get("emergency_cancelled"):
                cancelled.append({"symbol": symbol, "reason": "emergency_cancelled"})
                continue

            iep = iep_data.get(symbol)
            result = self._process_tip(tip, iep, trade_date)

            if result["action"] == "confirm":
                confirmed.append(result)
            else:
                cancelled.append(result)

        # Lock all confirmed tips
        locked_tips = []
        for r in confirmed:
            locked = {**r["tip"], "status": "Confirmed", "locked_at": datetime.utcnow().isoformat() + "Z"}
            locked_tips.append(locked)

        for r in cancelled:
            cancelled_tip = {
                "symbol": r.get("symbol", ""),
                "status": "Cancelled at pre-open",
                "cancel_reason": r.get("reason", ""),
                "cancelled_at": datetime.utcnow().isoformat() + "Z",
            }
            locked_tips.append(cancelled_tip)

        self.store.update_state(trade_date, {
            LOCKED_TIPS_KEY: locked_tips,
            STAGE2_STATUS_KEY: "published",
            "stage2_published_at": datetime.utcnow().isoformat() + "Z",
        })

        self.store.append_audit({
            "event": "stage2_auto_published",
            "trade_date": trade_date.isoformat(),
            "confirmed_count": len(confirmed),
            "cancelled_count": len(cancelled),
            "confirmed_symbols": [r["symbol"] for r in confirmed],
            "cancelled_symbols": [r.get("symbol") for r in cancelled],
        })

        logger.info(
            "Stage 2: %d confirmed, %d cancelled for %s",
            len(confirmed), len(cancelled), trade_date
        )
        return {
            "confirmed": confirmed,
            "cancelled": cancelled,
            "locked_tips": locked_tips,
        }

    # ── Emergency Cancel ──────────────────────────────────────────────────

    def emergency_cancel_tip(
        self,
        trade_date: date,
        symbol: str,
        analyst_id: str,
        reason: str,
    ) -> Dict[str, Any]:
        """Cancel a single tip. Logged with who, when, why."""
        state = self.store.read_state(trade_date)
        locked = state.get(LOCKED_TIPS_KEY, [])
        watchlist = state.get("watchlist", [])

        updated_locked = False
        for tip in locked:
            if tip.get("symbol") == symbol:
                tip["status"] = "Emergency cancelled"
                tip["emergency_cancel_reason"] = reason
                tip["emergency_cancel_by"] = analyst_id
                tip["emergency_cancel_at"] = datetime.utcnow().isoformat() + "Z"
                updated_locked = True

        # Also mark in watchlist (pre-stage2)
        for tip in watchlist:
            if tip.get("symbol") == symbol:
                tip["emergency_cancelled"] = True
                tip["emergency_cancel_reason"] = reason
                tip["emergency_cancel_by"] = analyst_id
                tip["emergency_cancel_at"] = datetime.utcnow().isoformat() + "Z"

        updates = {}
        if updated_locked:
            updates[LOCKED_TIPS_KEY] = locked
        updates["watchlist"] = watchlist
        self.store.update_state(trade_date, updates)

        self.store.append_audit({
            "event": "emergency_cancel_tip",
            "trade_date": trade_date.isoformat(),
            "symbol": symbol,
            "analyst_id": analyst_id,
            "reason": reason,
        })

        logger.warning("EMERGENCY CANCEL: %s cancelled by %s — %s", symbol, analyst_id, reason)
        return {"cancelled": True, "symbol": symbol, "analyst_id": analyst_id, "reason": reason}

    def emergency_cancel_day(
        self,
        trade_date: date,
        analyst_id: str,
        reason: str,
    ) -> Dict[str, Any]:
        """Day-level kill switch — cancels all remaining tips for the day."""
        state = self.store.read_state(trade_date)
        locked = state.get(LOCKED_TIPS_KEY, [])
        cancelled_symbols = []

        for tip in locked:
            if tip.get("status") not in ("Emergency cancelled", "Cancelled at pre-open"):
                tip["status"] = "Emergency cancelled"
                tip["emergency_cancel_reason"] = reason
                tip["emergency_cancel_by"] = analyst_id
                tip["emergency_cancel_at"] = datetime.utcnow().isoformat() + "Z"
                cancelled_symbols.append(tip.get("symbol"))

        self.store.update_state(trade_date, {
            LOCKED_TIPS_KEY: locked,
            KILL_SWITCH_KEY: True,
            "kill_switch_by": analyst_id,
            "kill_switch_reason": reason,
            "kill_switch_at": datetime.utcnow().isoformat() + "Z",
        })

        self.store.append_audit({
            "event": "emergency_cancel_day",
            "trade_date": trade_date.isoformat(),
            "analyst_id": analyst_id,
            "reason": reason,
            "cancelled_symbols": cancelled_symbols,
        })

        logger.warning(
            "EMERGENCY CANCEL DAY: %d tips cancelled by %s — %s",
            len(cancelled_symbols), analyst_id, reason
        )
        return {
            "day_cancelled": True,
            "cancelled_count": len(cancelled_symbols),
            "analyst_id": analyst_id,
            "reason": reason,
        }

    # ── Internal ──────────────────────────────────────────────────────────

    def _process_tip(
        self, tip: Dict, iep: Optional[float], trade_date: date
    ) -> Dict[str, Any]:
        symbol = tip["symbol"]
        bias = tip.get("bias", "Bullish")

        # Fallback to 9:15 open if IEP missing
        if iep is None or iep <= 0:
            logger.warning("%s: IEP missing — will fall back to 9:15 open (delayed trigger from 9:30)", symbol)
            return {
                "action": "cancel",
                "symbol": symbol,
                "reason": "iep_missing_fallback_to_open",
                "tip": {**tip, "iep_used": None, "fallback_to_open": True},
            }

        # Get prev close for gap check
        prev_close = tip.get("prev_close", iep)
        gap_pct = ((iep - prev_close) / prev_close * 100) if prev_close else 0

        # Cancel if IEP gaps adversely against bias
        if bias == "Bullish" and gap_pct < -MAX_ADVERSE_GAP_PCT:
            return {
                "action": "cancel",
                "symbol": symbol,
                "reason": f"iep_gaps_against_bias_{gap_pct:.1f}pct",
                "tip": tip,
            }

        # Get technicals stored in tip
        atr = tip.get("atr", iep * 0.01)
        pivot = tip.get("pivot", iep * 0.995)
        r1 = tip.get("r1", iep * 1.005)
        r2 = tip.get("r2", iep * 1.012)
        s1 = tip.get("s1", iep * 0.995)

        planned_reward = tip.get("planned_reward_pts", atr * 1.5)

        # Cancel if IEP gap already consumed too much of planned reward
        gap_pts = abs(iep - prev_close)
        if planned_reward > 0 and gap_pts / planned_reward > MAX_IEP_GAP_VS_REWARD_PCT:
            return {
                "action": "cancel",
                "symbol": symbol,
                "reason": f"iep_gap_consumed_{gap_pts:.1f}pts_of_{planned_reward:.1f}reward",
                "tip": tip,
            }

        levels = _make_level(iep, atr, pivot, r1, r2, s1, bias)
        if levels is None:
            return {
                "action": "cancel",
                "symbol": symbol,
                "reason": "rr_below_minimum",
                "tip": tip,
            }

        confirmed_tip = {
            **tip,
            **levels,
            "iep_used": iep,
            "iep_gap_pct": round(gap_pct, 2),
            "disclaimer": "Intraday trading carries a high risk of loss.",
            "mode_banner": "Paper / Internal mode. Not investment advice.",
        }

        return {
            "action": "confirm",
            "symbol": symbol,
            "levels": levels,
            "tip": confirmed_tip,
        }

    def _fetch_iep(self, trade_date: date, symbols: List[str]) -> Dict[str, float]:
        """Fetch IEP from broker adapter; fall back to empty dict on failure."""
        if self.broker is None:
            logger.warning("Stage 2: no broker adapter — IEP unavailable, tips will be cancelled")
            return {}
        try:
            result = {}
            for sym in symbols:
                quote = self.broker.get_preopen_quote(sym)
                if quote and quote.get("iep"):
                    result[sym] = float(quote["iep"])
            return result
        except Exception as e:
            logger.error("Stage 2: IEP fetch failed: %s", e)
            return {}

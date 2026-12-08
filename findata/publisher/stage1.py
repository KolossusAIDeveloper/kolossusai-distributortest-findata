"""
Stage 1 Publisher — ~8:45 AM IST.

Writes analyst-approved watchlist to the daily state file.
Fail-closed: nothing publishes if no approval received.
Every approval/rejection is logged to the hash-chained audit log.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

STAGE1_STATUS_KEY = "stage1_status"
WATCHLIST_KEY = "watchlist"
CANDIDATES_KEY = "candidates"


class Stage1Publisher:
    """
    Manages Stage 1: candidate list → analyst approval → published watchlist.

    State machine per trading day:
        pending → approved / rejected (per stock)
        overall: awaiting_approval → published / no_approval
    """

    def __init__(self, store):
        self.store = store

    # ── Write candidates (called after 8:10 AM scoring run) ──────────────

    def set_candidates(self, trade_date: date, candidates: List[Dict[str, Any]]) -> None:
        """Write generated tip candidates to state; ready for analyst review."""
        self.store.update_state(trade_date, {
            CANDIDATES_KEY: candidates,
            STAGE1_STATUS_KEY: "awaiting_approval",
            "stage1_candidates_set_at": datetime.utcnow().isoformat() + "Z",
        })
        self.store.append_audit({
            "event": "stage1_candidates_set",
            "trade_date": trade_date.isoformat(),
            "count": len(candidates),
            "symbols": [c.get("symbol") for c in candidates],
        })
        logger.info("Stage 1: %d candidates set for %s", len(candidates), trade_date)

    # ── Analyst approval actions ──────────────────────────────────────────

    def approve_stock(
        self,
        trade_date: date,
        symbol: str,
        analyst_id: str,
        notes: str = "",
    ) -> Dict[str, Any]:
        """Approve a single stock. Returns updated state."""
        return self._update_stock_decision(
            trade_date, symbol, "approved", analyst_id, notes
        )

    def reject_stock(
        self,
        trade_date: date,
        symbol: str,
        analyst_id: str,
        reason: str = "",
    ) -> Dict[str, Any]:
        """Reject a single stock from the watchlist."""
        return self._update_stock_decision(
            trade_date, symbol, "rejected", analyst_id, reason
        )

    def publish_watchlist(
        self,
        trade_date: date,
        analyst_id: str,
    ) -> Dict[str, Any]:
        """
        Finalise Stage 1: collect all approved stocks → write watchlist.
        Fail-closed: if no stocks approved, sets status to no_approval.
        """
        state = self.store.read_state(trade_date)
        candidates = state.get(CANDIDATES_KEY, [])

        approved = [
            c for c in candidates
            if c.get("decision") == "approved"
        ]

        if not approved:
            self.store.update_state(trade_date, {
                STAGE1_STATUS_KEY: "no_approval",
                "stage1_published_at": datetime.utcnow().isoformat() + "Z",
            })
            self.store.append_audit({
                "event": "stage1_no_approval",
                "trade_date": trade_date.isoformat(),
                "analyst_id": analyst_id,
                "reason": "No stocks approved — nothing published (fail-closed)",
            })
            logger.warning("Stage 1: no stocks approved for %s — fail-closed", trade_date)
            return {"published": False, "reason": "no_approval", "watchlist": []}

        watchlist = [
            {**c, "stage1_published_at": datetime.utcnow().isoformat() + "Z"}
            for c in approved
        ]

        self.store.update_state(trade_date, {
            WATCHLIST_KEY: watchlist,
            STAGE1_STATUS_KEY: "published",
            "stage1_published_at": datetime.utcnow().isoformat() + "Z",
            "stage1_analyst_id": analyst_id,
        })

        self.store.append_audit({
            "event": "stage1_watchlist_published",
            "trade_date": trade_date.isoformat(),
            "analyst_id": analyst_id,
            "count": len(watchlist),
            "symbols": [w["symbol"] for w in watchlist],
        })

        logger.info(
            "Stage 1: watchlist published — %d stocks approved by %s",
            len(watchlist), analyst_id
        )
        return {"published": True, "watchlist": watchlist, "count": len(watchlist)}

    def get_status(self, trade_date: date) -> Dict[str, Any]:
        """Return current Stage 1 status and candidate list."""
        state = self.store.read_state(trade_date)
        return {
            "status": state.get(STAGE1_STATUS_KEY, "not_started"),
            "candidates": state.get(CANDIDATES_KEY, []),
            "watchlist": state.get(WATCHLIST_KEY, []),
            "candidates_set_at": state.get("stage1_candidates_set_at"),
            "published_at": state.get("stage1_published_at"),
        }

    # ── Internal ──────────────────────────────────────────────────────────

    def _update_stock_decision(
        self,
        trade_date: date,
        symbol: str,
        decision: str,
        analyst_id: str,
        notes: str,
    ) -> Dict[str, Any]:
        state = self.store.read_state(trade_date)
        candidates = state.get(CANDIDATES_KEY, [])

        updated = False
        for c in candidates:
            if c.get("symbol") == symbol:
                c["decision"] = decision
                c["decision_by"] = analyst_id
                c["decision_notes"] = notes
                c["decision_at"] = datetime.utcnow().isoformat() + "Z"
                updated = True
                break

        if not updated:
            raise ValueError(f"Symbol {symbol!r} not found in candidates for {trade_date}")

        self.store.update_state(trade_date, {CANDIDATES_KEY: candidates})
        self.store.append_audit({
            "event": f"stage1_stock_{decision}",
            "trade_date": trade_date.isoformat(),
            "symbol": symbol,
            "analyst_id": analyst_id,
            "notes": notes,
        })
        logger.info("Stage 1: %s %s by %s", symbol, decision, analyst_id)
        return {"symbol": symbol, "decision": decision, "analyst_id": analyst_id}

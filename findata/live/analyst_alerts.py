"""
Analyst alert approval queue — Phase 6.

During the live phase (9:15 AM – 3:30 PM) the system may raise
Caution or Exit_Early_Advisory alerts that need analyst approval
before being promoted to push notifications or status changes.

Queue is backed by the daily JSON state file (atomic writes).
Every approval / rejection is written to the hash-chained audit log.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, asdict
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


class AlertType(str, Enum):
    CAUTION        = "Caution"
    EXIT_ADVISORY  = "Exit_Advisory"
    CANCEL         = "Cancel"


class AlertDecision(str, Enum):
    PENDING  = "Pending"
    APPROVED = "Approved"
    REJECTED = "Rejected"


@dataclass
class AnalystAlert:
    alert_id: str
    symbol: str
    alert_type: AlertType
    reason: str
    raised_at: str           # ISO-8601 IST
    decision: AlertDecision  = AlertDecision.PENDING
    decided_at: Optional[str] = None
    analyst_id: Optional[str] = None
    analyst_note: str = ""

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["alert_type"] = self.alert_type.value
        d["decision"]   = self.decision.value
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "AnalystAlert":
        return cls(
            alert_id   = d["alert_id"],
            symbol     = d["symbol"],
            alert_type = AlertType(d["alert_type"]),
            reason     = d["reason"],
            raised_at  = d["raised_at"],
            decision   = AlertDecision(d.get("decision", "Pending")),
            decided_at = d.get("decided_at"),
            analyst_id = d.get("analyst_id"),
            analyst_note = d.get("analyst_note", ""),
        )


class AnalystAlertQueue:
    """
    Thread-safe in-memory queue for live-phase analyst alerts.

    Usage:
        queue = AnalystAlertQueue(store)
        aid = queue.raise_alert(symbol, AlertType.CAUTION, "RSI overbought")
        queue.approve(aid, analyst_id="analyst1", note="Agree, momentum fading")
        # or
        queue.reject(aid, analyst_id="analyst1", note="False signal — ignore")
    """

    def __init__(self, store=None):
        self._alerts: Dict[str, AnalystAlert] = {}
        self._lock = threading.Lock()
        self._store = store  # FileStore for audit logging
        self._counter = 0

    def raise_alert(self, symbol: str, alert_type: AlertType,
                    reason: str) -> str:
        """Add a new alert to the queue. Returns the alert_id."""
        with self._lock:
            self._counter += 1
            alert_id = f"alert_{datetime.now(IST).strftime('%Y%m%d_%H%M%S')}_{self._counter:03d}"
            alert = AnalystAlert(
                alert_id   = alert_id,
                symbol     = symbol,
                alert_type = alert_type,
                reason     = reason,
                raised_at  = datetime.now(IST).isoformat(),
            )
            self._alerts[alert_id] = alert

        if self._store:
            self._store.append_audit({
                "event":      "analyst_alert_raised",
                "alert_id":   alert_id,
                "symbol":     symbol,
                "alert_type": alert_type.value,
                "reason":     reason,
                "raised_at":  alert.raised_at,
            })

        return alert_id

    def approve(self, alert_id: str, analyst_id: str, note: str = "") -> AnalystAlert:
        return self._decide(alert_id, AlertDecision.APPROVED, analyst_id, note)

    def reject(self, alert_id: str, analyst_id: str, note: str = "") -> AnalystAlert:
        return self._decide(alert_id, AlertDecision.REJECTED, analyst_id, note)

    def _decide(self, alert_id: str, decision: AlertDecision,
                analyst_id: str, note: str) -> AnalystAlert:
        with self._lock:
            alert = self._alerts.get(alert_id)
            if alert is None:
                raise ValueError(f"Unknown alert: {alert_id}")
            if alert.decision != AlertDecision.PENDING:
                raise ValueError(f"Alert {alert_id} already decided: {alert.decision.value}")
            alert.decision    = decision
            alert.decided_at  = datetime.now(IST).isoformat()
            alert.analyst_id  = analyst_id
            alert.analyst_note = note

        if self._store:
            self._store.append_audit({
                "event":       "analyst_alert_decided",
                "alert_id":    alert_id,
                "symbol":      alert.symbol,
                "alert_type":  alert.alert_type.value,
                "decision":    decision.value,
                "analyst_id":  analyst_id,
                "note":        note,
                "decided_at":  alert.decided_at,
            })

        return alert

    def pending(self) -> List[AnalystAlert]:
        with self._lock:
            return [a for a in self._alerts.values()
                    if a.decision == AlertDecision.PENDING]

    def all_alerts(self) -> List[AnalystAlert]:
        with self._lock:
            return list(self._alerts.values())

    def get(self, alert_id: str) -> Optional[AnalystAlert]:
        return self._alerts.get(alert_id)

    def snapshot(self) -> List[Dict[str, Any]]:
        """Serialisable list for the state file."""
        with self._lock:
            return [a.to_dict() for a in self._alerts.values()]

    def load_snapshot(self, items: List[Dict[str, Any]]):
        """Restore from the state file on restart."""
        with self._lock:
            for d in items:
                alert = AnalystAlert.from_dict(d)
                self._alerts[alert.alert_id] = alert

"""
Push notification service — Phase 6.

Sends Firebase Cloud Messaging (FCM) push notifications for tip events.
Credentials come from env vars only. If FIREBASE_SERVER_KEY is not set,
all sends are logged but not transmitted (graceful degradation).

Non-critical push cap: max 3 non-critical events per tip per day.
Quiet period: 3:15 PM – 3:30 PM IST — only square-off events are sent.
"""

from __future__ import annotations

import json
import logging
import os
from collections import defaultdict
from datetime import datetime, time
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")

# Events considered non-critical (subject to cap and quiet period)
NON_CRITICAL_EVENTS = {"caution", "exit_advisory", "expired"}
# Events always sent regardless of quiet period
ALWAYS_SEND_EVENTS  = {"square_off", "emergency_cancel"}

QUIET_START = time(15, 15)
QUIET_END   = time(15, 30)
NON_CRITICAL_CAP = 3  # per tip per day


class NotificationService:
    """
    Firebase FCM push notification stub.

    When FIREBASE_SERVER_KEY env var is set, sends real FCM requests.
    Without it, logs the payload and returns gracefully — suitable for
    all testing and shadow-morning phases.
    """

    def __init__(self):
        self._server_key = os.getenv("FIREBASE_SERVER_KEY", "")
        self._topic_prefix = os.getenv("FIREBASE_TOPIC_PREFIX", "findata_tips")
        self._non_critical_counts: Dict[str, int] = defaultdict(int)
        self._sent_log: list = []

    def send(self, symbol: str, event: str, **kwargs: Any) -> bool:
        """
        Send a push notification for a tip event.

        Returns True if the notification was sent (or would be sent in live mode).
        Returns False if suppressed by cap or quiet period.
        """
        now_ist = datetime.now(IST)
        t = now_ist.time()

        # Quiet period: only ALWAYS_SEND events go through
        in_quiet = QUIET_START <= t <= QUIET_END
        if in_quiet and event not in ALWAYS_SEND_EVENTS:
            logger.debug("Notification suppressed (quiet period): %s %s", symbol, event)
            return False

        # Non-critical cap
        if event in NON_CRITICAL_EVENTS:
            key = f"{symbol}:{event}"
            if self._non_critical_counts[key] >= NON_CRITICAL_CAP:
                logger.debug("Notification suppressed (cap): %s %s", symbol, event)
                return False
            self._non_critical_counts[key] += 1

        payload = self._build_payload(symbol, event, now_ist, **kwargs)
        self._sent_log.append(payload)

        if not self._server_key:
            logger.info("[FCM STUB] Would send: %s", json.dumps(payload, default=str))
            return True

        return self._send_fcm(payload)

    def _build_payload(self, symbol: str, event: str,
                        now: datetime, **kwargs) -> Dict[str, Any]:
        titles = {
            "triggered":       f"🟢 {symbol} — Entry triggered",
            "sl_hit":          f"🔴 {symbol} — Stop-loss hit",
            "target_hit":      f"🎯 {symbol} — Target hit",
            "expired":         f"⏰ {symbol} — Tip expired",
            "caution":         f"⚠️ {symbol} — Caution flag",
            "exit_advisory":   f"🚪 {symbol} — Exit advisory",
            "square_off":      f"🔔 {symbol} — Square off now (3:15 PM)",
            "cancel":          f"❌ {symbol} — Tip cancelled",
            "emergency_cancel":f"🚨 {symbol} — Emergency cancel",
        }
        p = kwargs.get('price') or 0.0
        bodies = {
            "triggered":       f"Entry at ₹{p:.2f} | SL ₹{kwargs.get('sl') or 0:.2f} | T1 ₹{kwargs.get('target1') or 0:.2f}",
            "sl_hit":          f"SL hit at ₹{p:.2f}",
            "target_hit":      f"T{kwargs.get('which', '?')} hit at ₹{p:.2f}",
            "expired":         "Not triggered by 11:00 AM",
            "caution":         str(kwargs.get("reason", "Market conditions changed")),
            "exit_advisory":   str(kwargs.get("reason", "Consider exiting position")),
            "square_off":      "Market closes in 15 min — mandatory square off",
            "cancel":          str(kwargs.get("reason", "Tip cancelled")),
            "emergency_cancel":str(kwargs.get("reason", "Emergency cancel by analyst")),
        }
        return {
            "to":           f"/topics/{self._topic_prefix}_{symbol.lower()}",
            "notification": {
                "title": titles.get(event, f"{symbol} — {event}"),
                "body":  bodies.get(event, event),
            },
            "data": {
                "symbol":    symbol,
                "event":     event,
                "timestamp": now.isoformat(),
                **{k: str(v) for k, v in kwargs.items()},
            },
            "android": {"priority": "high"},
            "apns":    {"headers": {"apns-priority": "10"}},
        }

    def _send_fcm(self, payload: Dict[str, Any]) -> bool:
        """Send via FCM HTTP v1 API. Returns True on success."""
        try:
            import urllib.request
            data = json.dumps(payload).encode()
            req  = urllib.request.Request(
                "https://fcm.googleapis.com/fcm/send",
                data=data,
                headers={
                    "Authorization": f"key={self._server_key}",
                    "Content-Type":  "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                result = json.loads(resp.read())
                ok = result.get("success", 0) > 0
                if not ok:
                    logger.warning("FCM send failed: %s", result)
                return ok
        except Exception as exc:
            logger.warning("FCM send error: %s", exc)
            return False

    @property
    def sent_log(self) -> list:
        return list(self._sent_log)

    def reset_daily_caps(self):
        """Call at market open to reset per-tip non-critical counters."""
        self._non_critical_counts.clear()

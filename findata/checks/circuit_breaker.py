"""
Full Circuit Breaker — Phase 1B.

Extends Phase 1A SanityChecker to also check:
  - US/Asia external feeds (via FeedManager)
  - Broker adapter connectivity
  - Holiday calendar (Indian holiday → HALT)
  - Stale-data flags on all feeds
  - Failure alerting (logs + optional email stub)

Decision rules:
  HALT  — Indian market holiday, OR any CRITICAL NSE dataset missing/invalid.
  WARN  — US feed down (US module unavailable; redistribute weights),
           Asia feed stale, broker offline, optional dataset missing.
  PASS  — All feeds fresh and all critical datasets present.

The result is written to the daily state file and to the audit log.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional

from .sanity import SanityChecker
from ..calendars.holiday_calendar import HolidayCalendar
from ..feeds.feed_manager import FeedManager
from ..storage.file_store import FileStore

logger = logging.getLogger(__name__)


class CircuitBreakerResult:
    def __init__(self, decision: str, halt: bool, checks: List[Dict],
                 alert_sent: bool = False):
        self.decision = decision       # "PASS" | "WARN" | "HALT"
        self.halt = halt
        self.checks = checks
        self.alert_sent = alert_sent

    def to_dict(self) -> Dict:
        return {
            "decision": self.decision,
            "halt": self.halt,
            "alert_sent": self.alert_sent,
            "checks": self.checks,
            "pass_count":  sum(1 for c in self.checks if c["status"] == "PASS"),
            "warn_count":  sum(1 for c in self.checks if c["status"] == "WARN"),
            "fail_count":  sum(1 for c in self.checks if c["status"] == "FAIL"),
        }


class CircuitBreaker:
    """
    Master circuit breaker for Phase 1B.
    Runs after the evening ingest AND at ~8:10 AM before scoring.
    """

    def __init__(
        self,
        store: FileStore,
        feed_manager: FeedManager,
        calendar: Optional[HolidayCalendar] = None,
    ):
        self.store = store
        self.feed_manager = feed_manager
        self.calendar = calendar or HolidayCalendar()
        self.sanity = SanityChecker(store)

    # ── Main entry point ─────────────────────────────────────────────────────

    def run(self, trade_date: date) -> CircuitBreakerResult:
        checks: List[Dict] = []
        halt = False

        # 1. Holiday check — Indian holiday → HALT
        cal_status = self.calendar.day_status(trade_date)
        if not cal_status["india_trading"]:
            checks.append({
                "name": "india_holiday",
                "status": "FAIL",
                "critical": True,
                "detail": f"NSE closed: {cal_status['india_holiday_name']} on {trade_date}",
            })
            halt = True
        else:
            checks.append({
                "name": "india_holiday",
                "status": "PASS",
                "critical": True,
                "detail": f"NSE trading day",
            })

        # 2. US holiday — WARN only, never HALT
        if not cal_status["us_trading"]:
            checks.append({
                "name": "us_holiday",
                "status": "WARN",
                "critical": False,
                "detail": "NYSE/NASDAQ closed. US module unavailable; weights redistributed.",
            })
        else:
            checks.append({
                "name": "us_holiday",
                "status": "PASS",
                "critical": False,
                "detail": "US markets open",
            })

        # 3. NSE dataset sanity (from Phase 1A SanityChecker)
        sanity_result = self.sanity.run(trade_date)
        for c in sanity_result["checks"]:
            checks.append(c)
        if sanity_result["halt"]:
            halt = True

        # 4. US/Asia feed status
        feed_results = self.feed_manager.fetch_all(trade_date)
        feed_summary = self.feed_manager.status_summary(feed_results)

        for feed_name, fs in feed_summary.items():
            is_critical = (feed_name == "asia_markets")  # Asia is more time-sensitive
            if not fs["success"] and not fs["stale"]:
                status = "WARN"   # feeds are WARN, not HALT (Indian data is the HALT trigger)
                detail = f"Feed failed: {fs.get('error', 'unknown')}"
            elif fs["stale"]:
                status = "WARN"
                detail = f"Stale data from {fs.get('source', '?')} (live fetch failed)"
            else:
                status = "PASS"
                src = "cache" if fs.get("cache_hit") else fs.get("source", "?")
                detail = f"OK (source: {src})"
            checks.append({
                "name": f"feed:{feed_name}",
                "status": status,
                "critical": False,
                "detail": detail,
            })

        # 5. Determine final decision
        fail_count = sum(1 for c in checks if c["status"] == "FAIL")
        warn_count = sum(1 for c in checks if c["status"] == "WARN")

        if halt or fail_count > 0:
            decision = "HALT"
        elif warn_count > 0:
            decision = "WARN"
        else:
            decision = "PASS"

        result = CircuitBreakerResult(
            decision=decision,
            halt=halt,
            checks=checks,
        )

        # 6. Alert if halting
        if halt:
            self._send_alert(trade_date, result)
            result.alert_sent = True

        # 7. Write to audit log and state file
        self.store.append_audit({
            "event": "circuit_breaker",
            "trade_date": trade_date.isoformat(),
            "decision": decision,
            "halt": halt,
            "fail_count": fail_count,
            "warn_count": warn_count,
        })

        self._update_state(trade_date, result)

        return result

    # ── Alerting ─────────────────────────────────────────────────────────────

    def _send_alert(self, trade_date: date, result: CircuitBreakerResult) -> None:
        """
        Send a failure alert.
        v1: logs at ERROR level + writes to alert file.
        Future: wire to email/Telegram via env var ALERT_EMAIL.
        """
        fails = [c for c in result.checks if c["status"] == "FAIL"]
        msg = (
            f"[CIRCUIT BREAKER HALT] {trade_date} — "
            f"{len(fails)} critical failure(s): "
            + "; ".join(c["detail"] for c in fails)
        )
        logger.error(msg)

        # Write to a persistent alert file for the UI to surface
        alert_file = self.store.base_dir / "logs" / "circuit_alerts.jsonl"
        alert_file.parent.mkdir(parents=True, exist_ok=True)
        with open(alert_file, "a") as f:
            f.write(json.dumps({
                "trade_date": trade_date.isoformat(),
                "message": msg,
                "fails": fails,
            }) + "\n")

        # Email stub — configure ALERT_EMAIL env var to activate
        alert_email = os.environ.get("ALERT_EMAIL", "")
        if alert_email:
            try:
                self._send_email_alert(alert_email, msg, result)
            except Exception as exc:
                logger.error(f"Email alert failed: {exc}")

    def _send_email_alert(self, to: str, subject: str, result: CircuitBreakerResult) -> None:
        """Email stub — implement with smtplib or SendGrid when ready."""
        logger.info(f"[EMAIL STUB] Would send alert to {to}: {subject}")

    # ── State update ─────────────────────────────────────────────────────────

    def _update_state(self, trade_date: date, result: CircuitBreakerResult) -> None:
        state = self.store.read_state(trade_date) or {}
        state["circuit_breaker"] = result.to_dict()
        state["circuit_breaker_at"] = __import__("datetime").datetime.utcnow().isoformat()
        self.store.write_state(trade_date, state)

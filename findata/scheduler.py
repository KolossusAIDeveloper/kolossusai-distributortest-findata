"""
In-process pipeline scheduler using APScheduler.

Fires the shadow morning pipeline at the correct IST times every weekday:
  08:10 IST (02:40 UTC) — circuit_breaker + full morning run
  09:10 IST (03:40 UTC) — lock_levels (IEP / 9:15 open proxy)

Runs inside the same process as the FastAPI/Streamlit server so no
separate host-machine cron is needed. The state file it writes is on
the same filesystem the API reads from, so /api/tips/today immediately
returns real data after the 9:10 run.

Usage (called from entrypoint.sh or main app startup):
    from findata.scheduler import start_scheduler
    start_scheduler()
"""
from __future__ import annotations

import logging
import os
from datetime import date, datetime, timezone

logger = logging.getLogger(__name__)

try:
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger
    APSCHEDULER_AVAILABLE = True
except ImportError:
    APSCHEDULER_AVAILABLE = False
    logger.warning("APScheduler not installed — in-process scheduler disabled")


def _run_morning_pipeline(stage: str) -> None:
    """Run one stage of the shadow morning pipeline (non-blocking worker)."""
    from findata.calendars.holiday_calendar import HolidayCalendar
    from findata.shadow.morning_pipeline import (
        circuit_breaker_check,
        publish_watchlist,
        lock_levels,
        _ensure_dirs,
    )

    cal = HolidayCalendar()
    today = date.today()
    day_status = cal.day_status(today)

    if day_status == "HALT_NO_PUBLISH":
        logger.info("[scheduler] %s is a market holiday — skipping %s", today, stage)
        return

    _ensure_dirs()
    use_mock = os.environ.get("PIPELINE_MOCK", "false").lower() == "true"

    logger.info("[scheduler] Running stage=%s date=%s mock=%s", stage, today, use_mock)

    try:
        if stage == "morning_run":
            circuit_breaker_check(today, use_mock=use_mock)
            # Auto-approve watchlist in shadow mode (analyst approval via admin page
            # is the proper path; this ensures the state file is always populated
            # for the API even without a human at the keyboard during shadow mornings)
            publish_watchlist(today, use_mock=use_mock)
        elif stage == "lock_levels":
            lock_levels(today, use_mock=use_mock)
    except Exception as exc:
        logger.error("[scheduler] stage=%s FAILED: %s", stage, exc, exc_info=True)


def start_scheduler() -> None:
    """Start the background APScheduler. Call once at server startup."""
    if not APSCHEDULER_AVAILABLE:
        logger.warning("[scheduler] APScheduler unavailable — skipping in-process schedule")
        return

    scheduler = BackgroundScheduler(timezone="Asia/Kolkata")

    # 08:10 IST weekdays — circuit breaker + watchlist publish
    scheduler.add_job(
        _run_morning_pipeline,
        trigger=CronTrigger(
            day_of_week="mon-fri",
            hour=8,
            minute=10,
            timezone="Asia/Kolkata",
        ),
        args=["morning_run"],
        id="morning_run",
        replace_existing=True,
        misfire_grace_time=300,  # 5 min grace — if server was restarting
    )

    # 09:10 IST weekdays — lock levels from IEP / 9:15 open proxy
    scheduler.add_job(
        _run_morning_pipeline,
        trigger=CronTrigger(
            day_of_week="mon-fri",
            hour=9,
            minute=10,
            timezone="Asia/Kolkata",
        ),
        args=["lock_levels"],
        id="lock_levels",
        replace_existing=True,
        misfire_grace_time=300,
    )

    scheduler.start()
    logger.info(
        "[scheduler] APScheduler started — morning_run@08:10 IST, lock_levels@09:10 IST (weekdays)"
    )

    # Always refresh live feeds on startup (clears stale/mock cache)
    # then seed today's state file if it doesn't exist
    _refresh_live_feeds()
    _seed_today_if_missing()

    return scheduler


def _refresh_live_feeds() -> None:
    """
    On server startup, purge any mock-sourced feed cache files and fetch
    live data via yfinance so the API immediately returns real prices.
    Skipped when PIPELINE_MOCK=true (test/offline mode).
    """
    use_mock = os.environ.get("PIPELINE_MOCK", "false").lower() == "true"
    if use_mock:
        logger.info("[scheduler] PIPELINE_MOCK=true — skipping live feed refresh at startup")
        return

    try:
        import json as _j
        from pathlib import Path as _Path
        from datetime import date as _date

        feeds_dir = _Path("data/feeds")
        today = _date.today()

        # Purge mock-sourced cache files so BaseFeed re-fetches live
        purged = 0
        for feed_name in ("us_markets", "asia_markets"):
            feed_dir = feeds_dir / feed_name
            if not feed_dir.exists():
                continue
            for f in list(feed_dir.glob("*.json")):
                try:
                    raw = _j.loads(f.read_text())
                    src = raw.get("source", "")
                    inner = raw.get("data", {})
                    if isinstance(inner, dict):
                        q = inner.get("quotes", inner)
                        if isinstance(q, dict) and q:
                            src = next(iter(q.values()), {}).get("source", src)
                    if src == "mock":
                        f.unlink(missing_ok=True)
                        purged += 1
                except Exception:
                    pass

        if purged:
            logger.info("[scheduler] Purged %d mock cache file(s) before live fetch", purged)

        from findata.feeds.feed_manager import FeedManager
        mgr = FeedManager(cache_dir=feeds_dir, use_mock=False)
        result = mgr.fetch_all(as_of=today)
        for name, r in result.items():
            if r.success:
                logger.info("[scheduler] Live feed refreshed: %s source=%s", name, r.source)
            else:
                logger.warning("[scheduler] Live feed %s failed: %s", name, r.error)
    except Exception as exc:
        logger.warning("[scheduler] Live feed refresh failed: %s", exc)


def _seed_today_if_missing() -> None:
    """
    If today's state file is absent and market is open, run the full pipeline
    once immediately at startup so the API isn't empty on a cold boot.
    Only runs between 06:00 and 15:30 IST to avoid unnecessary work.
    """
    from pathlib import Path

    today = date.today()
    state_path = Path("state") / f"{today}.json"
    if state_path.exists():
        logger.info("[scheduler] state file exists for %s — skipping seed run", today)
        return

    now_ist = datetime.now(timezone.utc).astimezone(
        __import__("zoneinfo", fromlist=["ZoneInfo"]).ZoneInfo("Asia/Kolkata")
    )
    hour = now_ist.hour

    if not (6 <= hour < 15):
        logger.info("[scheduler] Outside trading hours (%02d:xx IST) — skipping seed run", hour)
        return

    logger.info("[scheduler] No state file for %s — running seed pipeline on startup", today)
    try:
        _run_morning_pipeline("morning_run")
        if hour >= 9:
            _run_morning_pipeline("lock_levels")
    except Exception as exc:
        logger.error("[scheduler] Seed run failed: %s", exc, exc_info=True)

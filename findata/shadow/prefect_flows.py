"""
Prefect flows for shadow morning schedule.

Deploy:
    prefect deploy findata/shadow/prefect_flows.py:shadow_circuit_breaker  --cron "40 2 * * 1-5"
    prefect deploy findata/shadow/prefect_flows.py:shadow_watchlist         --cron "15 3 * * 1-5"
    prefect deploy findata/shadow/prefect_flows.py:shadow_lock_levels       --cron "40 3 * * 1-5"

(UTC equivalents of 8:10 / 8:45 / 9:10 AM IST)

Manual run (no Prefect needed):
    python -m findata.shadow.morning_pipeline --stage full --date 2026-12-08
    python -m findata.shadow.morning_pipeline --stage full --date 2026-12-08 --mock
"""
from __future__ import annotations

import logging
from datetime import date

logger = logging.getLogger(__name__)

try:
    from prefect import flow, task
    PREFECT_AVAILABLE = True
except ImportError:
    PREFECT_AVAILABLE = False
    def flow(fn=None, **kw): return fn if fn is not None else (lambda f: f)
    def task(fn=None, **kw): return fn if fn is not None else (lambda f: f)


@flow(name="shadow-circuit-breaker", retries=2, retry_delay_seconds=60)
def shadow_circuit_breaker(trade_date: str | None = None, use_mock: bool = False):
    from findata.shadow.morning_pipeline import circuit_breaker_check
    td = date.fromisoformat(trade_date) if trade_date else date.today()
    result = circuit_breaker_check(td, use_mock=use_mock)
    if result["status"] == "HALT":
        raise RuntimeError(f"Circuit breaker HALT for {td}: {result['checks']}")
    return result


@flow(name="shadow-watchlist", retries=1, retry_delay_seconds=30)
def shadow_watchlist(trade_date: str | None = None, use_mock: bool = False):
    from findata.shadow.morning_pipeline import publish_watchlist
    td = date.fromisoformat(trade_date) if trade_date else date.today()
    return publish_watchlist(td, use_mock=use_mock)


@flow(name="shadow-lock-levels", retries=2, retry_delay_seconds=60)
def shadow_lock_levels(trade_date: str | None = None, use_mock: bool = False):
    from findata.shadow.morning_pipeline import lock_levels
    td = date.fromisoformat(trade_date) if trade_date else date.today()
    return lock_levels(td, use_mock=use_mock)

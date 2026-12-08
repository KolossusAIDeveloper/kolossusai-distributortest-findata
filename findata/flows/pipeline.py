"""
Prefect Flows — Phase 1B Daily Pipeline.

Three scheduled flows (all times IST):
  1. evening_ingest  — 6:00 PM. NSE EOD data download + completeness check #1.
  2. us_data_fetch   — 2:30 AM. US market close data.
  3. morning_run     — 8:10 AM. Asia feeds, circuit breaker (completeness check #2), halt-or-proceed.

Failure handling:
  - Tasks have retries with exponential back-off.
  - If HALT decision: state file is updated, alert is sent, flow exits with FAILED state.
  - Logs are written to logs/flows.log and to the audit trail.

Usage:
    prefect deploy findata/flows/pipeline.py:evening_ingest --cron "30 12 * * 1-5"
    prefect deploy findata/flows/pipeline.py:us_data_fetch  --cron "0 21 * * 1-5"
    prefect deploy findata/flows/pipeline.py:morning_run    --cron "40 2 * * 1-5"

(Times above are UTC equivalents of 6 PM / 2:30 AM / 8:10 AM IST)

If Prefect is not installed, flows can also be run directly:
    python -m findata.flows.pipeline --flow evening_ingest --date 2026-12-08
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# ── Lazy Prefect import — works without Prefect installed ───────────────────
try:
    from prefect import flow, task, get_run_logger
    from prefect.tasks import task_input_hash
    PREFECT_AVAILABLE = True
except ImportError:
    PREFECT_AVAILABLE = False
    # Provide no-op decorators so the module still loads
    def flow(fn=None, **kw):
        return fn if fn is not None else (lambda f: f)
    def task(fn=None, **kw):
        return fn if fn is not None else (lambda f: f)
    def get_run_logger():
        return logging.getLogger("prefect.stub")
    task_input_hash = None

# ── Project imports ──────────────────────────────────────────────────────────
DATA_DIR = Path("data")
LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(LOG_DIR / "flows.log"),
    ],
)


def _get_store():
    from findata.storage.file_store import FileStore
    return FileStore(base_dir=DATA_DIR)


def _get_feed_manager(use_mock: bool = True):
    from findata.feeds.feed_manager import FeedManager
    return FeedManager(cache_dir=DATA_DIR / "feeds", use_mock=use_mock)


def _get_circuit_breaker(store, feed_manager):
    from findata.checks.circuit_breaker import CircuitBreaker
    return CircuitBreaker(store=store, feed_manager=feed_manager)


# ════════════════════════════════════════════════════════════════════════════
# TASKS
# ════════════════════════════════════════════════════════════════════════════

@task(retries=3, retry_delay_seconds=[30, 90, 270], name="ingest_nse_eod")
def ingest_nse_eod(trade_date: date, use_mock: bool = True) -> dict:
    """Download and cache NSE EOD bhavcopy and ancillary files."""
    from findata.ingest.nse_eod import NSEEODIngestor
    from findata.adapters.mock_adapter import MockAdapter
    store = _get_store()
    adapter = MockAdapter() if use_mock else _get_live_nse_adapter()
    ingestor = NSEEODIngestor(adapter=adapter, store=store)
    result = ingestor.ingest_date(trade_date, force=False)
    logger.info(f"NSE EOD ingest for {trade_date}: {result.get('summary', 'done')}")
    return result


@task(retries=2, retry_delay_seconds=[60, 180], name="fetch_us_markets")
def fetch_us_markets(trade_date: date, use_mock: bool = True) -> dict:
    """Fetch US market close data (S&P, Nasdaq, VIX, ADRs, commodities)."""
    mgr = _get_feed_manager(use_mock=use_mock)
    result = mgr.fetch_us(trade_date)
    status = "ok" if result.success else "failed"
    stale_flag = " [STALE]" if result.stale else ""
    logger.info(f"US markets feed for {trade_date}: {status}{stale_flag}")
    return result.to_dict()


@task(retries=2, retry_delay_seconds=[30, 90], name="fetch_asia_markets")
def fetch_asia_markets(trade_date: date, use_mock: bool = True) -> dict:
    """Fetch Asia/Gift Nifty/USD-INR pre-market data."""
    mgr = _get_feed_manager(use_mock=use_mock)
    result = mgr.fetch_asia(trade_date)
    status = "ok" if result.success else "failed"
    stale_flag = " [STALE]" if result.stale else ""
    gift = result.data.get("gift_nifty_available", False) if result.data else False
    logger.info(f"Asia feed for {trade_date}: {status}{stale_flag}, Gift Nifty: {gift}")
    return result.to_dict()


@task(retries=1, name="run_circuit_breaker")
def run_circuit_breaker(trade_date: date, use_mock: bool = True) -> dict:
    """
    Run the full circuit breaker.
    If HALT, raises RuntimeError so Prefect marks the flow as FAILED.
    """
    store = _get_store()
    mgr = _get_feed_manager(use_mock=use_mock)
    cb = _get_circuit_breaker(store, mgr)
    result = cb.run(trade_date)
    summary = result.to_dict()
    logger.info(f"Circuit breaker for {trade_date}: {result.decision} "
                f"(fail={summary['fail_count']}, warn={summary['warn_count']})")
    if result.halt:
        raise RuntimeError(
            f"[CIRCUIT BREAKER HALT] {trade_date} — "
            + "; ".join(c["detail"] for c in result.checks if c["status"] == "FAIL")
        )
    return summary


@task(retries=1, name="run_sanity_check_1")
def run_sanity_check_1(trade_date: date) -> dict:
    """Completeness check #1 — runs after evening ingest."""
    store = _get_store()
    from findata.checks.sanity import SanityChecker
    checker = SanityChecker(store)
    result = checker.run(trade_date)
    logger.info(f"Sanity check #1 for {trade_date}: {result['summary']}")
    if result["halt"]:
        raise RuntimeError(f"Sanity check #1 HALT for {trade_date}: "
                           + str([c for c in result["checks"] if c["status"] == "FAIL"]))
    return result


# ════════════════════════════════════════════════════════════════════════════
# FLOWS
# ════════════════════════════════════════════════════════════════════════════

@flow(name="evening_ingest", description="6 PM IST: NSE EOD data download + completeness check #1")
def evening_ingest(trade_date: Optional[date] = None, use_mock: bool = True):
    """
    Scheduled: every weekday at ~6:00 PM IST (12:30 UTC).
    Prefect cron: "30 12 * * 1-5"
    """
    td = trade_date or date.today()
    logger.info(f"=== evening_ingest for {td} (mock={use_mock}) ===")

    ingest_result = ingest_nse_eod(td, use_mock=use_mock)
    sanity_result = run_sanity_check_1(td)

    logger.info(f"=== evening_ingest COMPLETE for {td} ===")
    return {"ingest": ingest_result, "sanity": sanity_result}


@flow(name="us_data_fetch", description="2:30 AM IST: US market close + futures data")
def us_data_fetch(trade_date: Optional[date] = None, use_mock: bool = True):
    """
    Scheduled: every weekday at ~2:30 AM IST (21:00 UTC previous day).
    Prefect cron: "0 21 * * 1-5"
    """
    td = trade_date or date.today()
    logger.info(f"=== us_data_fetch for {td} (mock={use_mock}) ===")

    result = fetch_us_markets(td, use_mock=use_mock)

    logger.info(f"=== us_data_fetch COMPLETE for {td} ===")
    return result


@task(retries=2, retry_delay_seconds=[30, 90], name="fetch_and_tag_announcements")
def fetch_and_tag_announcements(trade_date: date, force_refetch: bool = False) -> dict:
    """
    Fetch NSE/BSE corporate announcements for trade_date, run the deterministic
    event tagger over each one, and persist tagged results + news veto list to
    the daily state file via VetoFeeder.

    NSE primary → BSE fallback. Stale-data flag raised if both are unavailable.
    Vetoed symbols are written under `news_vetoed_symbols` and merged into the
    master `vetoed_symbols` key so the scoring engine excludes them automatically.
    """
    from findata.news.veto_feeder import VetoFeeder
    feeder = VetoFeeder(state_dir="state", announcements_dir="data/announcements")
    result = feeder.run(trade_date=trade_date, force_refetch=force_refetch)
    stale = "[STALE]" if result["stale_data"] else ""
    logger.info(
        f"Announcements for {trade_date}: {result['total_fetched']} fetched, "
        f"{result['total_tagged']} tagged, {len(result['vetoed_symbols'])} vetoed {stale}"
    )
    # Return a serialisable summary (strip full tagged list to keep flow state small)
    return {
        "date": result["date"],
        "total_fetched": result["total_fetched"],
        "total_tagged": result["total_tagged"],
        "vetoed_symbols": result["vetoed_symbols"],
        "stale_data": result["stale_data"],
    }


@task(retries=2, retry_delay_seconds=[30, 90], name="run_quality_gate_task")
def run_quality_gate_task(candidates: list, trade_date: date) -> dict:
    """Phase 4: Company Quality Gate — hard vetoes, soft penalties, quality score 0-100."""
    from findata.quality.quality_gate import run_quality_gate
    state_path = DATA_DIR / "state" / f"{trade_date}.json"
    ann_dir = DATA_DIR / "announcements"
    results = run_quality_gate(
        candidates=candidates,
        data_dir=str(DATA_DIR),
        state_path=str(state_path),
        today=trade_date,
        announcements_cache_dir=str(ann_dir),
    )
    passed = [r["symbol"] for r in results if r["quality_status"] == "Pass"]
    caution = [r["symbol"] for r in results if r["quality_status"] == "Caution"]
    blocked = [r["symbol"] for r in results if r["quality_status"] == "Block"]
    logger.info(
        f"Quality gate: {len(passed)} Pass, {len(caution)} Caution, {len(blocked)} Block"
    )
    return {
        "total": len(results),
        "passed": len(passed),
        "caution": len(caution),
        "blocked": len(blocked),
        "results": results,
    }


@flow(name="morning_run", description="8:10 AM IST: Asia feeds + announcements + quality gate + full circuit breaker")
def morning_run(trade_date: Optional[date] = None, use_mock: bool = True):
    """
    Scheduled: every weekday at ~8:10 AM IST (02:40 UTC).
    Prefect cron: "40 2 * * 1-5"

    This is the GATE: if circuit breaker HALTs, nothing is published today.
    Also runs the NSE/BSE announcements fetch + event tagging pipeline.
    """
    td = trade_date or date.today()
    logger.info(f"=== morning_run for {td} (mock={use_mock}) ===")

    asia_result = fetch_asia_markets(td, use_mock=use_mock)
    ann_result = fetch_and_tag_announcements(td)
    cb_result = run_circuit_breaker(td, use_mock=use_mock)

    # Phase 4: Quality Gate — run on candidate symbols from scoring engine
    # In live mode these come from the Phase 3 composite scorer;
    # for now use a representative Nifty 50 sample as candidates.
    from findata.adapters.mock_adapter import MOCK_SYMBOLS
    candidate_symbols = list(MOCK_SYMBOLS[:20])
    qg_result = run_quality_gate_task(candidates=candidate_symbols, trade_date=td)

    logger.info(f"=== morning_run COMPLETE for {td} — gate: {cb_result['decision']} ===")
    return {
        "asia": asia_result,
        "announcements": ann_result,
        "circuit_breaker": cb_result,
        "quality_gate": qg_result,
    }


# ── Utility to run as a live NSE adapter in future ──────────────────────────
def _get_live_nse_adapter():
    """Placeholder — wire up a real NSE adapter in Phase 1B+ when available."""
    from findata.adapters.mock_adapter import MockAdapter
    logger.warning("Live NSE adapter not configured; falling back to mock")
    return MockAdapter()


# ── CLI runner (no Prefect required) ────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run a FinData pipeline flow")
    parser.add_argument("--flow", choices=["evening_ingest", "us_data_fetch", "morning_run"],
                        required=True)
    parser.add_argument("--date", help="Trade date YYYY-MM-DD (default: today)")
    parser.add_argument("--live", action="store_true", help="Use live feeds (default: mock)")
    args = parser.parse_args()

    td = date.fromisoformat(args.date) if args.date else date.today()
    use_mock = not args.live

    flows_map = {
        "evening_ingest": evening_ingest,
        "us_data_fetch": us_data_fetch,
        "morning_run": morning_run,
    }
    result = flows_map[args.flow](trade_date=td, use_mock=use_mock)
    print(json.dumps(result, default=str, indent=2))

import json  # noqa: E402

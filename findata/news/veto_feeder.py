"""
VetoFeeder — reads tagged announcements and feeds vetoed symbols
into the daily JSON state file.

This is the clean public interface for Phase 3 news→pipeline integration.
Wraps the lower-level `announcements_pipeline` so callers don't need to
know about its internals.

Usage (called automatically by the morning_run Prefect flow):
    from findata.news.veto_feeder import VetoFeeder
    feeder = VetoFeeder(state_dir="state", announcements_dir="data/announcements")
    result = feeder.run(trade_date)

The result dict contains:
    vetoed_symbols  : list[str]  — symbols with hard-veto events today
    total_fetched   : int
    total_tagged    : int
    stale_data      : bool
    source          : "live" | "cache"
"""
from __future__ import annotations

import fcntl
import json
import logging
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


class VetoFeeder:
    """
    Runs the announcements pipeline and writes vetoed symbols into the
    daily state file under `news_vetoed_symbols`.

    Atomic write (temp-file + rename) + file lock prevents race conditions
    when the scheduler, admin page, and live engine read/write simultaneously.
    """

    def __init__(
        self,
        state_dir: str = "state",
        announcements_dir: str = "data/announcements",
    ) -> None:
        self._state_dir = Path(state_dir)
        self._ann_dir = Path(announcements_dir)

    # ------------------------------------------------------------------ #
    # Public API                                                           #
    # ------------------------------------------------------------------ #

    def run(
        self,
        trade_date: Optional[date] = None,
        force_refetch: bool = False,
    ) -> dict:
        """
        Fetch + tag announcements, then write vetoed symbols to state file.

        Returns:
            {
              "date": str,
              "vetoed_symbols": list[str],
              "total_fetched": int,
              "total_tagged": int,
              "stale_data": bool,
              "source": "live" | "cache",
            }
        """
        if trade_date is None:
            trade_date = date.today()

        from findata.feeds.announcements_pipeline import run_announcements_pipeline

        result = run_announcements_pipeline(
            for_date=trade_date,
            force_refetch=force_refetch,
        )

        vetoed = result.get("vetoed_symbols", [])
        self._write_vetoes_to_state(trade_date, vetoed, result)

        return {
            "date": result["date"],
            "vetoed_symbols": vetoed,
            "total_fetched": result["total_fetched"],
            "total_tagged": result["total_tagged"],
            "stale_data": result["stale_data"],
            "source": "live" if force_refetch else "cache_or_live",
        }

    def load_vetoed_symbols(self, trade_date: Optional[date] = None) -> list[str]:
        """
        Read the current veto list from the state file without re-fetching.
        Returns an empty list if the state file doesn't exist yet.
        """
        if trade_date is None:
            trade_date = date.today()
        state_path = self._state_dir / f"{trade_date.isoformat()}.json"
        if not state_path.exists():
            return []
        try:
            state = json.loads(state_path.read_text())
            return state.get("news_vetoed_symbols", [])
        except Exception as exc:
            logger.warning("VetoFeeder.load_vetoed_symbols error: %s", exc)
            return []

    def get_tagged_announcements(self, trade_date: Optional[date] = None) -> list[dict]:
        """Load previously tagged announcement records for the UI."""
        if trade_date is None:
            trade_date = date.today()
        from findata.feeds.announcements_pipeline import load_tagged
        return load_tagged(trade_date)

    # ------------------------------------------------------------------ #
    # Private helpers                                                      #
    # ------------------------------------------------------------------ #

    def _write_vetoes_to_state(
        self,
        trade_date: date,
        vetoed_symbols: list[str],
        pipeline_summary: dict,
    ) -> None:
        """
        Atomically merge news veto list into the daily state JSON file.

        Key written: `news_vetoed_symbols`  — symbols vetoed by news/announcements
        Also merged into: `vetoed_symbols`  — master veto set for the day
        """
        self._state_dir.mkdir(parents=True, exist_ok=True)
        state_path = self._state_dir / f"{trade_date.isoformat()}.json"
        lock_path = state_path.with_suffix(".lock")

        with open(lock_path, "w") as lock_fh:
            try:
                fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                logger.warning("VetoFeeder: state file locked — skipping veto write")
                return
            try:
                state: dict = {}
                if state_path.exists():
                    try:
                        state = json.loads(state_path.read_text())
                    except Exception:
                        state = {}

                # News-specific veto key (clear and replace — this run is authoritative)
                state["news_vetoed_symbols"] = sorted(set(vetoed_symbols))

                # Also merge into the master veto set
                existing_master = set(state.get("vetoed_symbols", []))
                state["vetoed_symbols"] = sorted(existing_master | set(vetoed_symbols))

                # Announcement summary metadata
                state["announcements_summary"] = {
                    "run_utc": datetime.now(timezone.utc).isoformat(),
                    "total_fetched": pipeline_summary.get("total_fetched", 0),
                    "total_tagged": pipeline_summary.get("total_tagged", 0),
                    "vetoed_count": len(vetoed_symbols),
                    "stale_data": pipeline_summary.get("stale_data", False),
                }

                # Atomic write
                tmp = tempfile.NamedTemporaryFile(
                    mode="w",
                    dir=self._state_dir,
                    delete=False,
                    suffix=".tmp",
                )
                json.dump(state, tmp, indent=2, default=str)
                tmp.flush()
                tmp.close()
                Path(tmp.name).replace(state_path)
                logger.info(
                    "VetoFeeder: wrote %d news vetoes to %s",
                    len(vetoed_symbols),
                    state_path,
                )
            finally:
                fcntl.flock(lock_fh, fcntl.LOCK_UN)

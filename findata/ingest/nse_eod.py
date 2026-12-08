"""
NSEEODIngestor — orchestrates the evening end-of-day ingest pipeline.

Runs between 6-8 PM IST (previous day's data).
Calls the adapter, writes Parquet, and runs completeness check #1.

Design rule: the morning run must NOT re-download; it loads cached history
and adds only overnight data. The ingestor skips dates already in the cache.
"""

from datetime import date
from typing import Dict, List, Optional

import pandas as pd

from ..adapters.base import BaseAdapter
from ..storage.file_store import FileStore


DATASETS = [
    "bhavcopy",
    "fo_bhavcopy",
    "fii_dii",
    "participant_oi",
    "bulk_block",
    "corporate_actions",
    "ban_list",
    "asm_gsm",
]


class NSEEODIngestor:
    """
    Evening ingest: fetch → validate → store for all NSE EOD datasets.
    Uses the adapter interface so the same code works with Mock, NSE, or broker.
    """

    def __init__(self, adapter: BaseAdapter, store: FileStore):
        self.adapter = adapter
        self.store = store

    def ingest_date(self, trade_date: date, force: bool = False) -> Dict:
        """
        Ingest all datasets for a single trade date.

        Args:
            trade_date: The NSE trading date to ingest.
            force: If True, skip cache-exists check (use for corrections only).

        Returns:
            A dict with keys: date, results (per-dataset), errors, warnings.
        """
        results = {}
        errors = []
        warnings = []

        fetch_map = {
            "bhavcopy": self.adapter.fetch_bhavcopy,
            "fo_bhavcopy": self.adapter.fetch_fo_bhavcopy,
            "fii_dii": self.adapter.fetch_fii_dii,
            "participant_oi": self.adapter.fetch_participant_oi,
            "bulk_block": self.adapter.fetch_bulk_block,
            "corporate_actions": self.adapter.fetch_corporate_actions,
            "ban_list": self.adapter.fetch_ban_list,
            "asm_gsm": self.adapter.fetch_asm_gsm,
        }

        for dataset, fetch_fn in fetch_map.items():
            result = self._ingest_one(dataset, trade_date, fetch_fn, force)
            results[dataset] = result
            if result.get("error"):
                errors.append(f"{dataset}: {result['error']}")
            if result.get("warning"):
                warnings.append(f"{dataset}: {result['warning']}")

        # Log the ingest run to the audit log
        self.store.append_audit({
            "event": "eod_ingest",
            "trade_date": trade_date.isoformat(),
            "adapter": self.adapter.name(),
            "datasets_ok": [k for k, v in results.items() if not v.get("error")],
            "datasets_failed": [k for k, v in results.items() if v.get("error")],
            "errors": errors,
            "warnings": warnings,
        })

        return {
            "date": trade_date.isoformat(),
            "results": results,
            "errors": errors,
            "warnings": warnings,
            "success": len(errors) == 0,
        }

    def _ingest_one(self, dataset: str, trade_date: date, fetch_fn, force: bool) -> Dict:
        # Skip if already cached (append-only: never silently re-download)
        if not force and self.store.read_parquet(dataset, trade_date) is not None:
            return {"status": "skipped", "reason": "already_cached", "rows": None}

        try:
            df, meta = fetch_fn(trade_date)
        except Exception as e:
            return {"status": "error", "error": str(e), "rows": None}

        if meta.get("error"):
            return {"status": "error", "error": meta["error"], "rows": None}

        if df is None or df.empty:
            # Empty result is OK for some datasets (e.g., no bulk deals today)
            return {"status": "ok_empty", "rows": 0, "source": meta.get("source")}

        if meta.get("stale"):
            warning = f"stale data from {meta.get('source', 'unknown')}"
        else:
            warning = None

        try:
            self.store.write_parquet(dataset, trade_date, df)
        except FileExistsError as e:
            return {"status": "skipped", "reason": str(e), "rows": len(df)}
        except Exception as e:
            return {"status": "error", "error": f"write failed: {e}", "rows": None}

        return {
            "status": "ok",
            "rows": len(df),
            "source": meta.get("source"),
            "warning": warning,
        }

    def missing_datasets(self, trade_date: date) -> List[str]:
        """Return list of datasets not yet cached for this date."""
        return [
            ds for ds in DATASETS
            if self.store.read_parquet(ds, trade_date) is None
        ]

    def ingest_range(self, start: date, end: date, force: bool = False) -> List[Dict]:
        """Ingest a range of dates (skips weekends; caller filters holidays)."""
        from datetime import timedelta
        results = []
        d = start
        while d <= end:
            if d.weekday() < 5:  # Mon-Fri only
                results.append(self.ingest_date(d, force=force))
            d += timedelta(days=1)
        return results

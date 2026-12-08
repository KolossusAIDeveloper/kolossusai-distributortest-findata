"""
FileStore — the single storage interface for FinData Phase 1A.

All business logic reads/writes through this class.
Swap the backend (Parquet→DB) here without touching other modules.
"""

import json
import fcntl
import os
import shutil
import tempfile
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd


class FileStore:
    """
    Storage backend: Parquet market data, atomic JSON state, append-only JSONL audit log.

    Layout:
        data/<dataset>/date=YYYY-MM-DD/part0.parquet  — market data, partitioned by date
        state/YYYY-MM-DD.json                          — daily runtime state (atomic writes)
        logs/audit.jsonl                               — hash-chained audit log
    """

    def __init__(self, base_dir: str = "data", state_dir: str = "state", audit_log: str = "logs/audit.jsonl"):
        self.base_dir = Path(base_dir)
        self.state_dir = Path(state_dir)
        self.audit_log_path = Path(audit_log)
        self._ensure_dirs()

    def _ensure_dirs(self):
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.audit_log_path.parent.mkdir(parents=True, exist_ok=True)

    # ─── Parquet market data ────────────────────────────────────────────────

    def parquet_path(self, dataset: str, trade_date: date) -> Path:
        """Return the Parquet file path for a given dataset and date."""
        p = self.base_dir / dataset / f"date={trade_date.isoformat()}" / "part0.parquet"
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def write_parquet(self, dataset: str, trade_date: date, df: pd.DataFrame):
        """Append-only write: write only if the file does not exist. Log corrections."""
        path = self.parquet_path(dataset, trade_date)
        if path.exists():
            raise FileExistsError(
                f"Parquet already exists for {dataset}/{trade_date}. "
                "Use write_parquet_correction() to log a correction."
            )
        df.to_parquet(path, index=False, compression="snappy")

    def write_parquet_correction(self, dataset: str, trade_date: date, df: pd.DataFrame, reason: str):
        """Overwrite a parquet file and log the correction in the audit log."""
        path = self.parquet_path(dataset, trade_date)
        df.to_parquet(path, index=False, compression="snappy")
        self.append_audit({
            "event": "data_correction",
            "dataset": dataset,
            "trade_date": trade_date.isoformat(),
            "reason": reason,
        })

    def read_parquet(self, dataset: str, trade_date: date) -> Optional[pd.DataFrame]:
        path = self.parquet_path(dataset, trade_date)
        if not path.exists():
            return None
        return pd.read_parquet(path)

    def read_parquet_range(self, dataset: str, start: date, end: date) -> pd.DataFrame:
        """Read and concatenate parquets for a date range."""
        frames = []
        d = start
        from datetime import timedelta
        while d <= end:
            df = self.read_parquet(dataset, d)
            if df is not None:
                frames.append(df)
            d += timedelta(days=1)
        if not frames:
            return pd.DataFrame()
        return pd.concat(frames, ignore_index=True)

    def dataset_dates(self, dataset: str) -> List[date]:
        """Return sorted list of dates available for a dataset."""
        base = self.base_dir / dataset
        if not base.exists():
            return []
        dates = []
        for p in base.iterdir():
            if p.is_dir() and p.name.startswith("date="):
                try:
                    dates.append(date.fromisoformat(p.name[5:]))
                except ValueError:
                    pass
        return sorted(dates)

    # ─── Atomic JSON state file ─────────────────────────────────────────────

    def state_path(self, trade_date: date) -> Path:
        return self.state_dir / f"{trade_date.isoformat()}.json"

    def read_state(self, trade_date: date) -> Dict[str, Any]:
        """Read the daily state file; return empty dict if not found."""
        path = self.state_path(trade_date)
        if not path.exists():
            return {}
        with open(path, "r") as f:
            return json.load(f)

    def write_state(self, trade_date: date, state: Dict[str, Any]):
        """
        Atomic write: write to a temp file then rename so the file is never half-written.
        Uses a file lock so multiple processes can't clobber each other.
        """
        path = self.state_path(trade_date)
        lock_path = path.with_suffix(".lock")

        with open(lock_path, "w") as lock_file:
            fcntl.flock(lock_file, fcntl.LOCK_EX)
            try:
                tmp = tempfile.NamedTemporaryFile(
                    mode="w", dir=path.parent, suffix=".tmp", delete=False
                )
                state["_last_updated"] = datetime.utcnow().isoformat() + "Z"
                json.dump(state, tmp, indent=2, default=str)
                tmp.close()
                os.replace(tmp.name, path)
            finally:
                fcntl.flock(lock_file, fcntl.LOCK_UN)

    def update_state(self, trade_date: date, updates: Dict[str, Any]):
        """Merge updates into the existing state atomically."""
        state = self.read_state(trade_date)
        state.update(updates)
        self.write_state(trade_date, state)

    # ─── Hash-chained audit log ─────────────────────────────────────────────

    def append_audit(self, record: Dict[str, Any]):
        """
        Append a record to the JSONL audit log.
        Each record stores sha256 of the previous record (hash chain).
        """
        import hashlib

        record = dict(record)
        record.setdefault("timestamp", datetime.utcnow().isoformat() + "Z")
        record.setdefault("seq", self._next_audit_seq())

        prev_hash = self._last_audit_hash()
        record["prev_hash"] = prev_hash

        line = json.dumps(record, default=str)
        record["hash"] = hashlib.sha256(line.encode()).hexdigest()
        final_line = json.dumps(record, default=str)

        with open(self.audit_log_path, "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                f.write(final_line + "\n")
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    def _last_audit_hash(self) -> str:
        """Return hash of the last audit record, or genesis hash if log is empty."""
        if not self.audit_log_path.exists():
            return "0" * 64
        last = ""
        with open(self.audit_log_path, "r") as f:
            for line in f:
                line = line.strip()
                if line:
                    last = line
        if not last:
            return "0" * 64
        try:
            return json.loads(last).get("hash", "0" * 64)
        except json.JSONDecodeError:
            return "0" * 64

    def _next_audit_seq(self) -> int:
        if not self.audit_log_path.exists():
            return 1
        count = 0
        with open(self.audit_log_path, "r") as f:
            for line in f:
                if line.strip():
                    count += 1
        return count + 1

    def read_audit_log(self) -> List[Dict[str, Any]]:
        if not self.audit_log_path.exists():
            return []
        records = []
        with open(self.audit_log_path, "r") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        records.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
        return records

    def verify_audit_log(self) -> Dict[str, Any]:
        """
        Verify the hash chain integrity of the audit log.
        Returns a dict with 'valid', 'total_records', 'broken_at_seq', 'errors'.
        """
        import hashlib

        records = self.read_audit_log()
        if not records:
            return {"valid": True, "total_records": 0, "broken_at_seq": None, "errors": []}

        errors = []
        prev_hash = "0" * 64

        for i, record in enumerate(records):
            stored_hash = record.get("hash", "")
            stored_prev = record.get("prev_hash", "")

            if stored_prev != prev_hash:
                errors.append({
                    "seq": record.get("seq", i + 1),
                    "error": f"prev_hash mismatch: expected {prev_hash[:16]}… got {stored_prev[:16]}…"
                })

            record_copy = {k: v for k, v in record.items() if k != "hash"}
            recomputed_line = json.dumps(record_copy, default=str)
            recomputed_hash = hashlib.sha256(recomputed_line.encode()).hexdigest()

            if recomputed_hash != stored_hash:
                errors.append({
                    "seq": record.get("seq", i + 1),
                    "error": "hash mismatch — record may have been tampered"
                })

            prev_hash = stored_hash

        return {
            "valid": len(errors) == 0,
            "total_records": len(records),
            "broken_at_seq": errors[0]["seq"] if errors else None,
            "errors": errors,
        }

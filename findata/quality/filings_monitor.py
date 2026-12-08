"""
Phase 4 — 30-day filings monitor.

Scans the JSONL announcements cache for a symbol and buckets findings into:
- material_filings  : last 7 days  (results, board meeting, auditor change, SEBI action)
- litigation_flags  : last 30 days (court, ED, fraud, default)
- rating_actions    : last 30 days
- block_bulk_flags  : last 30 days (from bulk/block deal CSV)

Returns a FilingFlags dataclass with:
  severity : "clear" | "caution" | "block"
  flags    : list[dict]  — {date, type, summary, source_link}
"""

from __future__ import annotations

import csv
import json
import os
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import List, Optional


# ── Tag sets that drive severity ────────────────────────────────────────────
_BLOCK_TAGS = {
    "regulatory_action", "fraud_allegation", "sebi_action",
    "auditor_change", "default",
}
_CAUTION_TAGS = {
    "results", "board_meeting", "rating_change", "management_change",
    "credit_downgrade", "litigation",
}
_MATERIAL_WINDOW_DAYS = 7
_LOOKBACK_DAYS = 30


@dataclass
class FilingFlags:
    severity: str = "clear"          # "clear" | "caution" | "block"
    flags: List[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"severity": self.severity, "flags": self.flags}


def check_filings(
    symbol: str,
    announcements_cache_dir: str,
    today: Optional[date] = None,
    bulk_deal_csv: Optional[str] = None,
) -> FilingFlags:
    """
    Scan tagged announcements cache for `symbol` and return FilingFlags.

    announcements_cache_dir: directory containing <date>_tagged.jsonl files
    bulk_deal_csv:           optional path to NSE bulk/block deal CSV
    """
    today = today or date.today()
    cutoff_30 = today - timedelta(days=_LOOKBACK_DAYS)
    cutoff_7 = today - timedelta(days=_MATERIAL_WINDOW_DAYS)

    flags: List[dict] = []
    severity = "clear"

    cache_dir = Path(announcements_cache_dir)

    # ── Scan JSONL cache ────────────────────────────────────────────────────
    if cache_dir.exists():
        for jl_file in sorted(cache_dir.glob("*_tagged.jsonl")):
            try:
                file_date_str = jl_file.stem.replace("_tagged", "")
                file_date = date.fromisoformat(file_date_str)
            except ValueError:
                continue

            if file_date < cutoff_30:
                continue

            with open(jl_file, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    # symbol match (case-insensitive)
                    rec_sym = (rec.get("symbol") or rec.get("SYMBOL") or "").upper()
                    if rec_sym != symbol.upper():
                        continue

                    tags = set(rec.get("tags") or [])
                    is_vetoed = rec.get("is_vetoed", False)
                    ann_date_str = rec.get("date") or rec.get("ANN_DATE") or str(file_date)
                    try:
                        ann_date = date.fromisoformat(str(ann_date_str)[:10])
                    except (ValueError, TypeError):
                        ann_date = file_date

                    if ann_date < cutoff_30:
                        continue

                    # Determine flag type and window bucket
                    flag_type = _classify_tags(tags, is_vetoed, ann_date, cutoff_7)
                    if flag_type is None:
                        continue

                    flag_severity = _flag_severity(tags, is_vetoed)
                    flag = {
                        "date": str(ann_date),
                        "type": flag_type,
                        "tags": list(tags),
                        "summary": rec.get("summary") or rec.get("title") or "",
                        "source_link": rec.get("source_link") or "",
                        "severity": flag_severity,
                    }
                    flags.append(flag)

                    if flag_severity == "block":
                        severity = "block"
                    elif flag_severity == "caution" and severity == "clear":
                        severity = "caution"

    # ── Scan bulk/block deal CSV ────────────────────────────────────────────
    if bulk_deal_csv and Path(bulk_deal_csv).exists():
        with open(bulk_deal_csv, newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                sym = (row.get("Symbol") or row.get("SYMBOL") or "").upper().strip()
                if sym != symbol.upper():
                    continue
                try:
                    deal_date = date.fromisoformat(
                        str(row.get("Date") or row.get("DEAL_DATE") or "")[:10]
                    )
                except (ValueError, TypeError):
                    continue
                if deal_date < cutoff_30:
                    continue
                flags.append({
                    "date": str(deal_date),
                    "type": "block_bulk_deal",
                    "tags": ["block_bulk_deal"],
                    "summary": f"Block/bulk deal — {row.get('ClientName') or row.get('CLIENT_NAME', '')}",
                    "source_link": "",
                    "severity": "caution",
                })
                if severity == "clear":
                    severity = "caution"

    # sort by date desc
    flags.sort(key=lambda x: x["date"], reverse=True)
    return FilingFlags(severity=severity, flags=flags)


def _classify_tags(tags: set, is_vetoed: bool, ann_date: date, cutoff_7: date) -> Optional[str]:
    """Return a human-readable bucket string or None if not relevant."""
    if is_vetoed or tags & _BLOCK_TAGS:
        return "material_filing" if ann_date >= cutoff_7 else "litigation_flag"
    if tags & _CAUTION_TAGS:
        if tags & {"results", "board_meeting", "auditor_change"} and ann_date >= cutoff_7:
            return "material_filing"
        if tags & {"rating_change", "credit_downgrade"}:
            return "rating_action"
        return "material_filing" if ann_date >= cutoff_7 else "caution_flag"
    return None


def _flag_severity(tags: set, is_vetoed: bool) -> str:
    if is_vetoed or tags & _BLOCK_TAGS:
        return "block"
    if tags & _CAUTION_TAGS:
        return "caution"
    return "clear"

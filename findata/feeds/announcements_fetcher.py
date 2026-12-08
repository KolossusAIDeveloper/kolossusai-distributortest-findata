"""
NSE/BSE Announcements Fetcher — Phase 3 wiring.

Fetches official corporate announcements from:
  Primary : NSE website (unofficial, unstable)
  Fallback: BSE API (more stable)

Results are cached to data/announcements/<YYYY-MM-DD>.jsonl (append-only,
deduplicated by announcement ID). The fetcher never silently overwrites
existing cache entries — corrections are logged.

Stale-data flag is raised when the last fetch was more than 90 minutes ago.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

import requests

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
NSE_URL = "https://www.nseindia.com/api/corporate-announcements?index=equities"
BSE_URL = (
    "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w"
    "?pageno=1&strCat=-1&strPrevDate={date}&strScrip=&strSearch=P&strToDate={date}&strType=C&subcategory=-1"
)
CACHE_DIR = Path("data/announcements")
STALE_MINUTES = 90
RETRY_DELAYS = [5, 15, 30]  # seconds between retries

NSE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def fetch_announcements(for_date: Optional[date] = None) -> list[dict]:
    """
    Fetch corporate announcements for *for_date* (defaults to today).

    Returns a list of normalised announcement dicts. Writes results to the
    daily JSONL cache. Deduplicates by announcement_id before writing.

    On failure of the primary source, falls back to BSE. If both fail,
    returns whatever is already in the cache (with stale_data=True).
    """
    if for_date is None:
        for_date = date.today()

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = CACHE_DIR / f"{for_date.isoformat()}.jsonl"
    existing = _load_cache(cache_path)
    existing_ids = {r["announcement_id"] for r in existing}

    new_records: list[dict] = []

    # ── Try NSE first ────────────────────────────────────────────────────────
    nse_raw = _fetch_nse(for_date)
    if nse_raw:
        for item in nse_raw:
            rec = _normalise_nse(item, for_date)
            if rec and rec["announcement_id"] not in existing_ids:
                new_records.append(rec)
                existing_ids.add(rec["announcement_id"])
        logger.info("NSE: %d new announcements for %s", len(new_records), for_date)
    else:
        logger.warning("NSE feed unavailable — trying BSE fallback")
        bse_raw = _fetch_bse(for_date)
        if bse_raw:
            for item in bse_raw:
                rec = _normalise_bse(item, for_date)
                if rec and rec["announcement_id"] not in existing_ids:
                    new_records.append(rec)
                    existing_ids.add(rec["announcement_id"])
            logger.info("BSE fallback: %d new announcements for %s", len(new_records), for_date)
        else:
            # ── nse-bse-api third fallback ───────────────────────────────────
            logger.warning("BSE feed unavailable — trying nse-bse-api fallback")
            try:
                from findata.feeds.nse_bse_api import get_adapter as _nba
                _adapter = _nba()
                if _adapter.is_available():
                    nba_result = _adapter.get_announcements()
                    if nba_result["ok"] and nba_result["data"]:
                        raw_list = nba_result["data"]
                        if isinstance(raw_list, dict):
                            raw_list = raw_list.get("data", [raw_list])
                        for item in (raw_list or []):
                            rec = _normalise_nse(item, for_date)
                            if rec and rec["announcement_id"] not in existing_ids:
                                rec["source"] = "nse_bse_api"
                                new_records.append(rec)
                                existing_ids.add(rec["announcement_id"])
                        if new_records:
                            logger.info(
                                "nse-bse-api fallback: %d new announcements for %s",
                                len(new_records), for_date,
                            )
            except Exception as e:
                logger.warning("nse-bse-api fallback error: %s", e)

            if not new_records:
                logger.error(
                    "All 3 feeds failed for %s (NSE, BSE, nse-bse-api) — serving cache only",
                    for_date,
                )
                for rec in existing:
                    rec["stale_data"] = True
                return existing

    # ── Append new records to cache ──────────────────────────────────────────
    if new_records:
        with cache_path.open("a", encoding="utf-8") as fh:
            for rec in new_records:
                fh.write(json.dumps(rec, default=str) + "\n")

    all_records = existing + new_records
    _write_fetch_meta(for_date)
    return all_records


def is_stale(for_date: Optional[date] = None) -> bool:
    """Return True if the last successful fetch was more than STALE_MINUTES ago."""
    if for_date is None:
        for_date = date.today()
    meta_path = CACHE_DIR / f"{for_date.isoformat()}.meta.json"
    if not meta_path.exists():
        return True
    try:
        meta = json.loads(meta_path.read_text())
        last_fetch = datetime.fromisoformat(meta["last_fetch_utc"])
        age_minutes = (datetime.now(timezone.utc) - last_fetch).total_seconds() / 60
        return age_minutes > STALE_MINUTES
    except Exception:
        return True


def load_cached(for_date: Optional[date] = None) -> list[dict]:
    """Load announcements from cache without fetching."""
    if for_date is None:
        for_date = date.today()
    cache_path = CACHE_DIR / f"{for_date.isoformat()}.jsonl"
    return _load_cache(cache_path)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _fetch_nse(for_date: date) -> list[dict] | None:
    session = requests.Session()
    # NSE requires a cookie — get it by visiting the main page first
    try:
        session.get("https://www.nseindia.com", headers=NSE_HEADERS, timeout=10)
    except Exception:
        pass  # cookie fetch failed; try without it

    for delay in [0] + RETRY_DELAYS:
        if delay:
            time.sleep(delay)
        try:
            resp = session.get(NSE_URL, headers=NSE_HEADERS, timeout=15)
            if resp.status_code == 200:
                data = resp.json()
                # NSE returns a list directly or under a key
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    for key in ("data", "announcements", "results"):
                        if key in data and isinstance(data[key], list):
                            return data[key]
            logger.warning("NSE returned HTTP %s", resp.status_code)
        except Exception as exc:
            logger.warning("NSE fetch attempt failed: %s", exc)
    return None


def _fetch_bse(for_date: date) -> list[dict] | None:
    date_str = for_date.strftime("%Y%m%d")
    url = BSE_URL.format(date=date_str)
    for delay in [0] + RETRY_DELAYS:
        if delay:
            time.sleep(delay)
        try:
            resp = requests.get(url, timeout=15)
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    for key in ("Table", "data", "announcements"):
                        if key in data and isinstance(data[key], list):
                            return data[key]
            logger.warning("BSE returned HTTP %s", resp.status_code)
        except Exception as exc:
            logger.warning("BSE fetch attempt failed: %s", exc)
    return None


def _normalise_nse(item: dict, for_date: date) -> dict | None:
    """Map an NSE API dict to our standard schema."""
    try:
        symbol = (item.get("symbol") or item.get("SYMBOL") or "").upper().strip()
        title = item.get("desc") or item.get("subject") or item.get("headline") or ""
        body = item.get("attchmntText") or item.get("body") or ""
        ann_id = item.get("an_dt") or item.get("id") or ""
        # Build a stable ID
        raw_id = f"NSE-{symbol}-{ann_id}-{title[:40]}"
        announcement_id = hashlib.md5(raw_id.encode()).hexdigest()
        return {
            "announcement_id": announcement_id,
            "source": "NSE",
            "symbol": symbol,
            "date": for_date.isoformat(),
            "title": title,
            "body": body,
            "fetched_utc": datetime.now(timezone.utc).isoformat(),
            "raw": item,
            "stale_data": False,
        }
    except Exception as exc:
        logger.warning("NSE normalise error: %s — %s", exc, item)
        return None


def _normalise_bse(item: dict, for_date: date) -> dict | None:
    """Map a BSE API dict to our standard schema."""
    try:
        symbol = (
            item.get("SCRIP_CD") or item.get("scrip_cd") or
            item.get("SYMBOL") or item.get("symbol") or ""
        )
        title = (
            item.get("NEWSSUB") or item.get("newssub") or
            item.get("headline") or item.get("subject") or ""
        )
        body = item.get("ATTACHMENTNAME") or item.get("body") or ""
        ann_id = item.get("NEWSID") or item.get("newsid") or item.get("id") or ""
        raw_id = f"BSE-{symbol}-{ann_id}-{title[:40]}"
        announcement_id = hashlib.md5(raw_id.encode()).hexdigest()
        return {
            "announcement_id": announcement_id,
            "source": "BSE",
            "symbol": str(symbol),
            "date": for_date.isoformat(),
            "title": title,
            "body": body,
            "fetched_utc": datetime.now(timezone.utc).isoformat(),
            "raw": item,
            "stale_data": False,
        }
    except Exception as exc:
        logger.warning("BSE normalise error: %s — %s", exc, item)
        return None


def _load_cache(cache_path: Path) -> list[dict]:
    if not cache_path.exists():
        return []
    records = []
    with cache_path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return records


def _write_fetch_meta(for_date: date) -> None:
    meta_path = CACHE_DIR / f"{for_date.isoformat()}.meta.json"
    meta = {
        "last_fetch_utc": datetime.now(timezone.utc).isoformat(),
        "date": for_date.isoformat(),
    }
    meta_path.write_text(json.dumps(meta, indent=2))

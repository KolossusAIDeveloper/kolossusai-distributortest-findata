"""
Announcements Pipeline — glue between the fetcher and the event tagger.

Called by the morning_run Prefect flow (~8:10 AM IST).  For every new
announcement fetched for today:
  1. Run it through the deterministic EventTagger.
  2. Optionally run it through the LLMSummarizer (if ANTHROPIC_API_KEY set).
  3. Merge the tagged result into the daily JSON state file.

The pipeline also writes a summary dict to
  data/announcements/<date>_tagged.jsonl
so the UI can serve it without re-running the tagger.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import date
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

CACHE_DIR = Path("data/announcements")


def run_announcements_pipeline(
    for_date: Optional[date] = None,
    force_refetch: bool = False,
) -> dict:
    """
    Fetch announcements, tag them, persist tagged results.

    Returns a summary dict:
      {
        "date": "YYYY-MM-DD",
        "total_fetched": int,
        "total_tagged": int,
        "vetoed_symbols": list[str],
        "stale_data": bool,
        "tagged": list[dict],   # full tagged records
      }
    """
    from findata.feeds.announcements_fetcher import (
        fetch_announcements,
        load_cached,
        is_stale,
    )
    from findata.phase3.event_tagger import EventTagger

    if for_date is None:
        for_date = date.today()

    # ── Fetch ────────────────────────────────────────────────────────────────
    if force_refetch or is_stale(for_date):
        records = fetch_announcements(for_date)
    else:
        records = load_cached(for_date)
        logger.info("Serving %d announcements from cache (not stale)", len(records))

    stale_flag = any(r.get("stale_data") for r in records)

    # ── Tag ──────────────────────────────────────────────────────────────────
    tagger = EventTagger()
    summarizer = _get_summarizer()

    tagged_records: list[dict] = []
    vetoed_symbols: set[str] = set()

    for rec in records:
        title = rec.get("title") or ""
        body = rec.get("body") or ""
        symbol = rec.get("symbol") or ""
        source = rec.get("source") or "NSE"

        try:
            # tag_announcement(title, body, source) → TaggedAnnouncement
            ta = tagger.tag_announcement(
                title=title,
                body=body,
                source=source,
            )
        except Exception as exc:
            logger.warning("Tagger failed for %s: %s", symbol, exc)
            continue

        tags = ta.tags
        vetoes = ta.veto_flags
        is_vetoed = len(vetoes) > 0

        # Compute score signal from tags/vetoes using the tagger's helper
        try:
            score_signal = tagger._compute_signal(tags, vetoes)
        except Exception:
            score_signal = -1.0 if is_vetoed else 0.0

        # LLM summary (optional, non-blocking)
        combined = f"{title}. {body}".strip()
        summary_text = ""
        if summarizer:
            try:
                summary_text = summarizer.summarize(
                    text=combined,
                    tags=tags,
                    symbol=symbol,
                )
            except Exception as exc:
                logger.warning("LLM summarizer failed: %s", exc)
                summary_text = _template_summary(tags, combined)
        else:
            summary_text = _template_summary(tags, combined)

        tagged = {
            "announcement_id": rec.get("announcement_id"),
            "source": source,
            "symbol": symbol,
            "date": rec.get("date"),
            "title": title,
            "summary": summary_text,
            "tags": tags,
            "vetoes": vetoes,
            "score_signal": score_signal,
            "is_vetoed": is_vetoed,
            "fetched_utc": rec.get("fetched_utc"),
            "stale_data": rec.get("stale_data", False),
        }
        tagged_records.append(tagged)

        if is_vetoed and symbol:
            vetoed_symbols.add(symbol)

    # ── Persist tagged results ───────────────────────────────────────────────
    tagged_path = CACHE_DIR / f"{for_date.isoformat()}_tagged.jsonl"
    tagged_path.parent.mkdir(parents=True, exist_ok=True)
    with tagged_path.open("w", encoding="utf-8") as fh:
        for t in tagged_records:
            fh.write(json.dumps(t, default=str) + "\n")

    # ── Update daily state file ──────────────────────────────────────────────
    _update_state_file(for_date, tagged_records, vetoed_symbols)

    summary = {
        "date": for_date.isoformat(),
        "total_fetched": len(records),
        "total_tagged": len(tagged_records),
        "vetoed_symbols": sorted(vetoed_symbols),
        "stale_data": stale_flag,
        "tagged": tagged_records,
    }
    logger.info(
        "Announcements pipeline done: %d fetched, %d tagged, %d vetoed",
        len(records), len(tagged_records), len(vetoed_symbols),
    )
    return summary


def load_tagged(for_date: Optional[date] = None) -> list[dict]:
    """Load previously tagged announcements from cache."""
    if for_date is None:
        for_date = date.today()
    tagged_path = CACHE_DIR / f"{for_date.isoformat()}_tagged.jsonl"
    if not tagged_path.exists():
        return []
    records = []
    with tagged_path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return records


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _get_summarizer():
    """Return an LLMSummarizer if ANTHROPIC_API_KEY is set, else None."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    try:
        from findata.phase3.llm_summarizer import LLMSummarizer
        return LLMSummarizer()
    except Exception as exc:
        logger.warning("Could not load LLMSummarizer: %s", exc)
        return None


def _template_summary(tags: list[str], text: str) -> str:
    """Fallback template summary when LLM is unavailable."""
    tag_str = ", ".join(tags) if tags else "general"
    excerpt = text[:120].rstrip()
    return f"[Auto-summary — LLM unavailable] This is a {tag_str} announcement. Excerpt: \"{excerpt}...\""


def _update_state_file(
    for_date: date,
    tagged_records: list[dict],
    vetoed_symbols: set[str],
) -> None:
    """Merge announcement results into the daily state JSON file."""
    import fcntl
    import tempfile

    state_dir = Path("state")
    state_dir.mkdir(exist_ok=True)
    state_path = state_dir / f"{for_date.isoformat()}.json"

    lock_path = state_path.with_suffix(".lock")
    with open(lock_path, "w") as lock_fh:
        try:
            fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            logger.warning("State file locked — skipping state update")
            return

        try:
            state: dict = {}
            if state_path.exists():
                try:
                    state = json.loads(state_path.read_text())
                except Exception:
                    state = {}

            state["announcements"] = {
                "last_run_utc": json.dumps(None),  # filled below
                "total_tagged": len(tagged_records),
                "vetoed_symbols": sorted(vetoed_symbols),
                "records": tagged_records,
            }
            # Also merge vetoed symbols into the top-level veto set if present
            existing_vetoes = set(state.get("vetoed_symbols", []))
            state["vetoed_symbols"] = sorted(existing_vetoes | vetoed_symbols)

            # Atomic write
            tmp = tempfile.NamedTemporaryFile(
                mode="w", dir=state_dir, delete=False, suffix=".tmp"
            )
            json.dump(state, tmp, indent=2, default=str)
            tmp.flush()
            tmp.close()
            Path(tmp.name).replace(state_path)
        finally:
            fcntl.flock(lock_fh, fcntl.LOCK_UN)

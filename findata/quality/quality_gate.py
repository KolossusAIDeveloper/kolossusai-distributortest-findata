"""
Phase 4 — Company Quality Gate.

Pipeline:
  1. load_veto_lists(data_dir)
  2. check_hard_vetoes(symbol, today, veto_lists)   → list[str]  (empty = no veto)
  3. score_soft_penalties(symbol, fundamentals)      → float  -8..0
  4. check_filings(symbol, ann_dir, today)           → FilingFlags
  5. compute_quality_score(hard_vetoes, penalty, filing_flags) → int 0..100
  6. quality_status(score)                           → "Pass"|"Caution"|"Block"
  7. run_quality_gate(candidates, data_dir, state_path) → annotated list
"""

from __future__ import annotations

import csv
import json
import os
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from findata.quality.filings_monitor import check_filings
from findata.storage.file_store import FileStore


# ── Hard-veto helpers ────────────────────────────────────────────────────────

def load_veto_lists(data_dir: str) -> Dict[str, Any]:
    """
    Load all veto list files from cache into memory.
    Returns a dict with keys:
      asm_gsm_symbols, ban_symbols, t2t_symbols,
      ex_dates (symbol → date), upcoming_results (symbol → date)
    """
    data_path = Path(data_dir)
    result: Dict[str, Any] = {
        "asm_gsm_symbols": set(),
        "ban_symbols": set(),
        "t2t_symbols": set(),
        "ex_dates": {},          # symbol → date
        "upcoming_results": {},  # symbol → date
    }

    # ── ASM/GSM list ──────────────────────────────────────────────────────
    for fname in ["asm.csv", "gsm.csv", "asm_gsm.csv"]:
        p = data_path / "ban_asm_gsm" / fname
        if not p.exists():
            # try flat
            p = data_path / fname
        if p.exists():
            with open(p, newline="", encoding="utf-8") as fh:
                reader = csv.DictReader(fh)
                for row in reader:
                    sym = (row.get("Symbol") or row.get("SYMBOL") or "").upper().strip()
                    if sym:
                        result["asm_gsm_symbols"].add(sym)

    # ── Parquet-cached ASM/GSM via FileStore ─────────────────────────────
    try:
        fs = FileStore(data_dir)
        df = fs.read_latest("ban_asm_gsm")
        if df is not None and len(df) > 0:
            sym_col = next(
                (c for c in df.columns if c.lower() in ("symbol", "sym")), None
            )
            if sym_col:
                result["asm_gsm_symbols"].update(
                    df[sym_col].astype(str).str.upper().str.strip().tolist()
                )
            # T2T flag
            t2t_col = next(
                (c for c in df.columns if "t2t" in c.lower() or "trade" in c.lower()), None
            )
            if t2t_col:
                t2t_df = df[df[t2t_col].astype(str).str.upper().isin(["Y", "YES", "1", "TRUE"])]
                if sym_col:
                    result["t2t_symbols"].update(
                        t2t_df[sym_col].astype(str).str.upper().str.strip().tolist()
                    )
    except Exception:
        pass

    # ── F&O ban list ──────────────────────────────────────────────────────
    for fname in ["fo_ban.csv", "ban_list.csv", "ban.csv"]:
        p = data_path / "ban_asm_gsm" / fname
        if not p.exists():
            p = data_path / fname
        if p.exists():
            with open(p, newline="", encoding="utf-8") as fh:
                reader = csv.DictReader(fh)
                for row in reader:
                    sym = (row.get("Symbol") or row.get("SYMBOL") or "").upper().strip()
                    if sym:
                        result["ban_symbols"].add(sym)
    try:
        fs = FileStore(data_dir)
        df = fs.read_latest("fo_ban")
        if df is not None and len(df) > 0:
            sym_col = next(
                (c for c in df.columns if c.lower() in ("symbol", "sym")), None
            )
            if sym_col:
                result["ban_symbols"].update(
                    df[sym_col].astype(str).str.upper().str.strip().tolist()
                )
    except Exception:
        pass

    # ── Corporate actions (ex-dates, record dates, results dates) ─────────
    try:
        fs = FileStore(data_dir)
        df = fs.read_latest("corporate_actions")
        if df is not None and len(df) > 0:
            sym_col = next(
                (c for c in df.columns if c.lower() in ("symbol", "sym")), None
            )
            date_col = next(
                (c for c in df.columns if "ex" in c.lower() or "record" in c.lower()), None
            )
            res_col = next(
                (c for c in df.columns if "result" in c.lower() or "board" in c.lower()), None
            )
            if sym_col and date_col:
                for _, row in df.iterrows():
                    sym = str(row[sym_col]).upper().strip()
                    try:
                        d = date.fromisoformat(str(row[date_col])[:10])
                        result["ex_dates"][sym] = d
                    except (ValueError, TypeError):
                        pass
            if sym_col and res_col:
                for _, row in df.iterrows():
                    sym = str(row[sym_col]).upper().strip()
                    try:
                        d = date.fromisoformat(str(row[res_col])[:10])
                        result["upcoming_results"][sym] = d
                    except (ValueError, TypeError):
                        pass
    except Exception:
        pass

    return result


def check_hard_vetoes(
    symbol: str,
    today: date,
    veto_lists: Dict[str, Any],
    announcements_cache_dir: Optional[str] = None,
) -> List[str]:
    """
    Return list of triggered hard-veto reasons.
    Empty list = no veto.
    """
    sym = symbol.upper().strip()
    vetoes: List[str] = []

    if sym in veto_lists.get("asm_gsm_symbols", set()):
        vetoes.append("ASM/GSM listed")
    if sym in veto_lists.get("t2t_symbols", set()):
        vetoes.append("T2T (trade-to-trade) segment")
    if sym in veto_lists.get("ban_symbols", set()):
        vetoes.append("F&O ban list")

    # Ex-date / record date within ±1 day
    ex_date = veto_lists.get("ex_dates", {}).get(sym)
    if ex_date and abs((ex_date - today).days) <= 1:
        vetoes.append(f"Pending corporate action ex-date {ex_date}")

    # Results/board meeting today or tomorrow
    res_date = veto_lists.get("upcoming_results", {}).get(sym)
    if res_date and 0 <= (res_date - today).days <= 1:
        vetoes.append(f"Results/board meeting on {res_date}")

    # Check announcements cache for hard-veto tags
    if announcements_cache_dir:
        ff = check_filings(sym, announcements_cache_dir, today)
        if ff.severity == "block":
            block_flags = [f for f in ff.flags if f.get("severity") == "block"]
            for bf in block_flags[:3]:
                vetoes.append(f"Filing block: {bf.get('type','?')} on {bf.get('date','?')}")

    return vetoes


def score_soft_penalties(
    symbol: str,
    fundamentals: Optional[Dict[str, Any]] = None,
) -> float:
    """
    Score 8 soft-penalty dimensions, each 0 (fine) or -1 (bad).
    Returns total penalty in range -8..0.

    Dimensions:
      1. Revenue trend (last 4Q)
      2. Profit/EPS trend
      3. Margin trend
      4. ROE / ROCE adequacy
      5. Debt / interest coverage (< 2x = bad)
      6. Operating cash flow vs profit
      7. Receivables trend
      8. Promoter stake / FII-MF holding trend
    """
    if not fundamentals:
        return 0.0  # no data = no penalty (conservative; use filing monitor for bad news)

    penalty = 0.0

    # 1. Revenue trend
    rev = fundamentals.get("revenue_growth_4q")  # list of 4 YoY % values
    if rev and len(rev) >= 2 and all(x < 0 for x in rev[-2:]):
        penalty -= 1

    # 2. Profit trend
    pat = fundamentals.get("pat_growth_4q")
    if pat and len(pat) >= 2 and all(x < 0 for x in pat[-2:]):
        penalty -= 1

    # 3. Margin trend
    margins = fundamentals.get("ebitda_margin_4q")
    if margins and len(margins) >= 2:
        if margins[-1] < margins[-2] - 2:  # fell > 2pp
            penalty -= 1

    # 4. ROE / ROCE
    roe = fundamentals.get("roe")
    roce = fundamentals.get("roce")
    if roe is not None and roe < 10:
        penalty -= 0.5
    if roce is not None and roce < 10:
        penalty -= 0.5

    # 5. Interest coverage
    icr = fundamentals.get("interest_coverage")
    if icr is not None and icr < 2:
        penalty -= 1

    # 6. OCF vs profit
    ocf_to_pat = fundamentals.get("ocf_to_pat")  # ratio; <0.5 = poor
    if ocf_to_pat is not None and ocf_to_pat < 0.5:
        penalty -= 1

    # 7. Rising receivables
    rec_days = fundamentals.get("receivables_days_4q")
    if rec_days and len(rec_days) >= 2 and rec_days[-1] > rec_days[-2] * 1.15:
        penalty -= 1

    # 8. Promoter / FII-MF holding trend
    promoter_pct = fundamentals.get("promoter_pledge_pct")
    if promoter_pct is not None and promoter_pct > 50:
        penalty -= 1
    promoter_trend = fundamentals.get("promoter_stake_change_4q")
    if promoter_trend is not None and promoter_trend < -3:
        penalty -= 0.5
    fii_mf_trend = fundamentals.get("fii_mf_holding_change_4q")
    if fii_mf_trend is not None and fii_mf_trend < -3:
        penalty -= 0.5

    return max(-8.0, penalty)


def compute_quality_score(
    hard_vetoes: List[str],
    penalty_score: float,
    filing_flags: Any,  # FilingFlags or dict
) -> int:
    """
    Map hard vetoes + soft penalties + filing flags to 0–100.
    Hard veto → always 0.
    """
    if hard_vetoes:
        return 0

    # Start at 100, deduct per soft-penalty point (each dim is 0 or -1)
    score = 100.0
    score += penalty_score * 10  # e.g. -3 penalty → -30 pts → 70

    # Filing flags adjustment
    severity = (
        filing_flags.severity
        if hasattr(filing_flags, "severity")
        else filing_flags.get("severity", "clear")
    )
    if severity == "block":
        return 0
    if severity == "caution":
        score -= 20

    return max(0, min(100, int(round(score))))


def quality_status(score: int, has_hard_veto: bool = False) -> str:
    """Return "Pass", "Caution", or "Block"."""
    if has_hard_veto or score < 40:
        return "Block"
    if score < 70:
        return "Caution"
    return "Pass"


# ── Main entry point ─────────────────────────────────────────────────────────

def run_quality_gate(
    candidates: List[str],
    data_dir: str,
    state_path: str,
    today: Optional[date] = None,
    announcements_cache_dir: Optional[str] = None,
    fundamentals_map: Optional[Dict[str, Dict]] = None,
) -> List[Dict[str, Any]]:
    """
    Run the full quality gate for each candidate symbol.

    - Loads veto lists from data_dir
    - Checks hard vetoes, soft penalties, filing flags
    - Computes quality_score (0–100) and quality_status
    - Atomically updates the daily JSON state file at state_path
    - Returns annotated list of dicts

    candidates: list of NSE symbol strings
    data_dir: root of local Parquet/CSV cache
    state_path: path to today's JSON state file
    fundamentals_map: optional dict of {SYMBOL: {fundamentals fields}}
    """
    today = today or date.today()
    fundamentals_map = fundamentals_map or {}

    # Derive announcements cache dir if not provided
    if announcements_cache_dir is None:
        ann_dir = Path(data_dir) / "announcements"
        announcements_cache_dir = str(ann_dir)

    veto_lists = load_veto_lists(data_dir)
    results: List[Dict[str, Any]] = []

    for symbol in candidates:
        sym = symbol.upper().strip()

        hard_vetoes = check_hard_vetoes(sym, today, veto_lists, announcements_cache_dir)
        fundamentals = fundamentals_map.get(sym) or {}
        penalty_score = score_soft_penalties(sym, fundamentals)
        filing_flags = check_filings(sym, announcements_cache_dir, today)

        score = compute_quality_score(hard_vetoes, penalty_score, filing_flags)
        status = quality_status(score, has_hard_veto=bool(hard_vetoes))

        # Build penalty_details summary
        penalty_details = _describe_penalties(sym, fundamentals, penalty_score)

        entry = {
            "symbol": sym,
            "quality_score": score,
            "quality_status": status,
            "veto_reasons": hard_vetoes,
            "penalty_score": round(penalty_score, 2),
            "penalty_details": penalty_details,
            "filing_severity": filing_flags.severity,
            "filing_flags": [f for f in filing_flags.flags[:10]],
        }
        results.append(entry)

    # Persist into daily state file (atomic write)
    _persist_to_state(state_path, results)

    return results


def _describe_penalties(symbol: str, fundamentals: dict, total: float) -> List[str]:
    details = []
    if not fundamentals:
        return details

    rev = fundamentals.get("revenue_growth_4q")
    if rev and len(rev) >= 2 and all(x < 0 for x in rev[-2:]):
        details.append("Falling revenue (last 2 quarters)")

    pat = fundamentals.get("pat_growth_4q")
    if pat and len(pat) >= 2 and all(x < 0 for x in pat[-2:]):
        details.append("Falling profit (last 2 quarters)")

    margins = fundamentals.get("ebitda_margin_4q")
    if margins and len(margins) >= 2 and margins[-1] < margins[-2] - 2:
        details.append(f"Margin compression ({margins[-2]:.1f}% → {margins[-1]:.1f}%)")

    roe = fundamentals.get("roe")
    if roe is not None and roe < 10:
        details.append(f"Low ROE ({roe:.1f}%)")

    roce = fundamentals.get("roce")
    if roce is not None and roce < 10:
        details.append(f"Low ROCE ({roce:.1f}%)")

    icr = fundamentals.get("interest_coverage")
    if icr is not None and icr < 2:
        details.append(f"Low interest coverage ({icr:.1f}x)")

    ocf = fundamentals.get("ocf_to_pat")
    if ocf is not None and ocf < 0.5:
        details.append(f"Poor OCF vs profit ({ocf:.2f}x)")

    promoter_pledge = fundamentals.get("promoter_pledge_pct")
    if promoter_pledge is not None and promoter_pledge > 50:
        details.append(f"High promoter pledge ({promoter_pledge:.1f}%)")

    return details


def _persist_to_state(state_path: str, results: List[Dict[str, Any]]) -> None:
    """Atomically merge quality gate results into the daily JSON state file."""
    state_path_obj = Path(state_path)
    state: Dict[str, Any] = {}

    if state_path_obj.exists():
        try:
            with open(state_path_obj, encoding="utf-8") as fh:
                state = json.load(fh)
        except (json.JSONDecodeError, OSError):
            state = {}

    state["quality_gate"] = {
        "run_at": str(date.today()),
        "results": results,
    }

    # Atomic write: write to temp then rename
    dir_ = state_path_obj.parent
    dir_.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=str(dir_), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2, default=str)
        os.replace(tmp_path, state_path_obj)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise

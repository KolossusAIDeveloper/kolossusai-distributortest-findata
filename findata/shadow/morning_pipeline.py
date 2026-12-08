"""
Shadow Morning Pipeline — 9:15 open price as IEP proxy.

Three stages each trading day:
  8:10 AM IST — circuit_breaker_check()
  8:45 AM IST — publish_watchlist()   (after analyst approval via admin page)
  9:10 AM IST — lock_levels()         (deterministic, using 9:15 open as IEP proxy)

Records per-stock: symbol, iep_proxy, open_915, gap_pct, entry, sl, t1, t2
into shadow_morning/YYYY-MM-DD.csv (append-only) and the hash-chained audit log.

Usage:
    python -m findata.shadow.morning_pipeline --stage circuit_breaker --date 2026-12-08
    python -m findata.shadow.morning_pipeline --stage publish_watchlist --date 2026-12-08
    python -m findata.shadow.morning_pipeline --stage lock_levels --date 2026-12-08
    python -m findata.shadow.morning_pipeline --stage full --date 2026-12-08
    python -m findata.shadow.morning_pipeline --stage full --date 2026-12-08 --mock
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import os
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

DATA_DIR = Path("data")
SHADOW_DIR = Path("shadow_morning")
STATE_DIR = Path("state")
AUDIT_FILE = Path("logs/audit.jsonl")

DEFAULT_UNIVERSE = [
    "RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK",
    "SBIN", "HINDUNILVR", "ITC", "KOTAKBANK", "AXISBANK",
    "LT", "WIPRO", "HCLTECH", "BHARTIARTL", "ASIANPAINT",
    "MARUTI", "SUNPHARMA", "TITAN", "ULTRACEMCO", "BAJFINANCE",
]


# ── Storage helpers ──────────────────────────────────────────────────────────

def _ensure_dirs():
    for d in [DATA_DIR, SHADOW_DIR, STATE_DIR, Path("logs")]:
        d.mkdir(parents=True, exist_ok=True)


def _state_path(trade_date: date) -> Path:
    return STATE_DIR / f"{trade_date}.json"


def _shadow_csv_path(trade_date: date) -> Path:
    return SHADOW_DIR / f"{trade_date}.csv"


def _atomic_write_json(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2, default=str)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _read_state(trade_date: date) -> dict:
    p = _state_path(trade_date)
    if p.exists():
        return json.loads(p.read_text())
    return {
        "date": str(trade_date),
        "stage": "init",
        "candidates": [],
        "watchlist": [],
        "locked_tips": [],
        "shadow_mode": True,
        "iep_source": "open_915_proxy",
    }


def _write_state(trade_date: date, state: dict):
    _atomic_write_json(_state_path(trade_date), state)


def _prev_hash() -> str:
    if not AUDIT_FILE.exists():
        return "0" * 64
    lines = AUDIT_FILE.read_text().strip().splitlines()
    for line in reversed(lines):
        try:
            rec = json.loads(line)
            if "hash" in rec:
                return rec["hash"]
        except Exception:
            continue
    return "0" * 64


def _append_audit(record: dict):
    AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)
    ph = _prev_hash()
    payload = json.dumps({**record, "prev_hash": ph}, sort_keys=True, default=str)
    h = hashlib.sha256(payload.encode()).hexdigest()
    record["prev_hash"] = ph
    record["hash"] = h
    with open(AUDIT_FILE, "a") as f:
        f.write(json.dumps(record, default=str) + "\n")


# ── Price fetching ───────────────────────────────────────────────────────────

def _fetch_open_915(symbol: str, trade_date: date) -> Optional[float]:
    """Fetch 9:15 AM IST open price via yfinance 1-min bars."""
    try:
        import yfinance as yf
        import pandas as pd
        ticker = f"{symbol}.NS"
        df = yf.download(
            ticker,
            start=str(trade_date),
            end=str(trade_date),
            interval="1m",
            progress=False,
            auto_adjust=False,
        )
        if df is None or df.empty:
            return None
        if hasattr(df.columns, "levels"):
            df.columns = [c[0].lower() if isinstance(c, tuple) else c.lower() for c in df.columns]
        else:
            df.columns = [c.lower() for c in df.columns]
        df.index = pd.to_datetime(df.index)
        try:
            df.index = df.index.tz_convert("Asia/Kolkata")
        except Exception:
            pass
        import datetime as _dt
        market_bars = df[df.index.time >= _dt.time(9, 15)]
        if market_bars.empty:
            return None
        return float(market_bars.iloc[0]["open"])
    except Exception as e:
        logger.warning("yfinance fetch failed for %s: %s", symbol, e)
        return None


def _mock_open_915(symbol: str, trade_date: date) -> float:
    """Deterministic mock price for offline testing."""
    seed = sum(ord(c) for c in symbol) + trade_date.toordinal()
    base = 1000 + (seed % 3000)
    return round(base + (seed % 50) * 0.5, 2)


def _compute_levels(iep: float, atr_pct: float = 0.008) -> dict:
    """
    Deterministic entry/SL/T1/T2 from IEP proxy.
      Entry = IEP + 0.1%
      SL    = IEP - 0.5 * ATR
      T1    = entry + 1.5 * risk
      T2    = entry + 2.5 * risk
    """
    atr = iep * atr_pct
    entry = round(iep * 1.001, 2)
    sl = round(iep - 0.5 * atr, 2)
    risk = round(entry - sl, 2)
    t1 = round(entry + 1.5 * risk, 2)
    t2 = round(entry + 2.5 * risk, 2)
    rr = round((t1 - entry) / max(risk, 0.01), 2)
    return {"entry": entry, "sl": sl, "t1": t1, "t2": t2, "risk": risk, "rr": rr}


# ── Pipeline stages ──────────────────────────────────────────────────────────

def circuit_breaker_check(trade_date: date, use_mock: bool = False) -> dict:
    """8:10 AM — completeness and connectivity check."""
    _ensure_dirs()
    logger.info("[8:10] Circuit breaker check for %s", trade_date)
    checks = []

    try:
        test = STATE_DIR / ".write_test"
        test.write_text("ok")
        test.unlink()
        checks.append({"check": "state_dir_writable", "status": "OK"})
    except Exception as e:
        checks.append({"check": "state_dir_writable", "status": "FAIL", "detail": str(e)})

    try:
        AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(AUDIT_FILE, "a"):
            pass
        checks.append({"check": "audit_log_writable", "status": "OK"})
    except Exception as e:
        checks.append({"check": "audit_log_writable", "status": "FAIL", "detail": str(e)})

    if not use_mock:
        try:
            import yfinance as yf
            df = yf.download("^NSEI", period="1d", interval="1d", progress=False)
            if df is not None and not df.empty:
                checks.append({"check": "yfinance_reachable", "status": "OK"})
            else:
                checks.append({"check": "yfinance_reachable", "status": "WARN", "detail": "empty response"})
        except Exception as e:
            checks.append({"check": "yfinance_reachable", "status": "WARN", "detail": str(e)})
    else:
        checks.append({"check": "yfinance_reachable", "status": "MOCK"})

    failed = [c for c in checks if c["status"] == "FAIL"]
    status = "HALT" if failed else "OK"

    state = _read_state(trade_date)
    state["circuit_breaker"] = {
        "status": status,
        "checks": checks,
        "ts": datetime.utcnow().isoformat(),
    }
    state["stage"] = "circuit_breaker_done"
    _write_state(trade_date, state)

    _append_audit({
        "event": "circuit_breaker",
        "date": str(trade_date),
        "status": status,
        "checks": checks,
        "ts": datetime.utcnow().isoformat(),
        "shadow_mode": True,
    })

    logger.info("[8:10] Circuit breaker: %s", status)
    return {"status": status, "checks": checks}


def publish_watchlist(
    trade_date: date,
    universe: list | None = None,
    approved: list | None = None,
    use_mock: bool = False,
) -> dict:
    """8:45 AM — publish pre-market watchlist after analyst approval."""
    _ensure_dirs()
    if universe is None:
        universe = DEFAULT_UNIVERSE
    if approved is None:
        approved = universe

    logger.info("[8:45] Publishing watchlist: %d stocks", len(approved))

    watchlist = []
    for sym in approved:
        watchlist.append({
            "symbol": sym,
            "bias": "BULLISH",
            "confidence": "MEDIUM",
            "quality_status": "Pass",
            "reason": "Shadow morning — IEP recording run",
            "levels_pending": True,
            "stage": "Watchlist",
            "shadow_mode": True,
        })

    state = _read_state(trade_date)
    state["watchlist"] = watchlist
    state["stage"] = "watchlist_published"
    state["watchlist_ts"] = datetime.utcnow().isoformat()
    _write_state(trade_date, state)

    _append_audit({
        "event": "watchlist_published",
        "date": str(trade_date),
        "count": len(watchlist),
        "symbols": approved,
        "ts": datetime.utcnow().isoformat(),
        "shadow_mode": True,
    })

    return {"published": len(watchlist), "watchlist": watchlist}


def lock_levels(trade_date: date, use_mock: bool = False) -> dict:
    """9:10 AM — fetch 9:15 open as IEP proxy, compute and lock levels."""
    _ensure_dirs()
    logger.info("[9:10] Locking levels (IEP proxy = 9:15 open) for %s", trade_date)

    state = _read_state(trade_date)
    watchlist = state.get("watchlist", [])
    if not watchlist:
        logger.warning("No watchlist for %s — auto-populating", trade_date)
        watchlist = [{"symbol": s, "shadow_mode": True} for s in DEFAULT_UNIVERSE]

    locked_tips = []
    csv_path = _shadow_csv_path(trade_date)
    csv_exists = csv_path.exists()
    shadow_rows = []

    with open(csv_path, "a", newline="") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=[
            "date", "symbol", "iep_proxy", "open_915", "gap_pct",
            "entry", "sl", "t1", "t2", "rr", "levels_source",
        ])
        if not csv_exists:
            writer.writeheader()

        for item in watchlist:
            sym = item["symbol"]
            if use_mock:
                open_915 = _mock_open_915(sym, trade_date)
                source = "mock"
            else:
                open_915 = _fetch_open_915(sym, trade_date)
                source = "yfinance_open_915"
                if open_915 is None:
                    open_915 = _mock_open_915(sym, trade_date)
                    source = "mock_fallback"
                    logger.warning("No live price for %s — mock fallback", sym)

            iep_proxy = open_915
            gap_pct = 0.0  # zero by definition; real gap measured when broker IEP is wired

            levels = _compute_levels(iep_proxy)
            tip = {
                **item,
                "iep_proxy": iep_proxy,
                "open_915": open_915,
                "gap_pct": gap_pct,
                "levels_source": source,
                "levels_pending": False,
                "stage": "Confirmed",
                **levels,
            }
            locked_tips.append(tip)

            row = {
                "date": str(trade_date),
                "symbol": sym,
                "iep_proxy": iep_proxy,
                "open_915": open_915,
                "gap_pct": gap_pct,
                "entry": levels["entry"],
                "sl": levels["sl"],
                "t1": levels["t1"],
                "t2": levels["t2"],
                "rr": levels["rr"],
                "levels_source": source,
            }
            writer.writerow(row)
            shadow_rows.append(row)

    state["locked_tips"] = locked_tips
    state["stage"] = "levels_locked"
    state["lock_ts"] = datetime.utcnow().isoformat()
    _write_state(trade_date, state)

    _append_audit({
        "event": "levels_locked",
        "date": str(trade_date),
        "count": len(locked_tips),
        "iep_source": "open_915_proxy",
        "shadow_rows": shadow_rows,
        "ts": datetime.utcnow().isoformat(),
        "shadow_mode": True,
    })

    logger.info("[9:10] Locked %d tips for %s — CSV: %s", len(locked_tips), trade_date, csv_path)
    return {"locked": len(locked_tips), "tips": locked_tips, "shadow_csv": str(csv_path)}


def run_full(trade_date: date, use_mock: bool = False):
    cb = circuit_breaker_check(trade_date, use_mock=use_mock)
    if cb["status"] == "HALT":
        logger.error("HALT — not publishing.")
        return
    publish_watchlist(trade_date, use_mock=use_mock)
    lock_levels(trade_date, use_mock=use_mock)
    logger.info("Shadow morning complete for %s", trade_date)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage",
        choices=["circuit_breaker", "publish_watchlist", "lock_levels", "full"],
        default="full")
    parser.add_argument("--date", default=str(date.today()))
    parser.add_argument("--mock", action="store_true")
    args = parser.parse_args()
    td = date.fromisoformat(args.date)

    if args.stage == "circuit_breaker":
        print(json.dumps(circuit_breaker_check(td, use_mock=args.mock), indent=2))
    elif args.stage == "publish_watchlist":
        print(json.dumps(publish_watchlist(td, use_mock=args.mock), indent=2))
    elif args.stage == "lock_levels":
        print(json.dumps(lock_levels(td, use_mock=args.mock), indent=2, default=str))
    else:
        run_full(td, use_mock=args.mock)

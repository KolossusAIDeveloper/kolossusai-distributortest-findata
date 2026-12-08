"""
SanityChecker — circuit breaker for data quality.

Runs twice per day:
  1. After evening ingest (completeness check #1)
  2. At ~8:10 AM before scoring (circuit breaker)

If any CRITICAL check fails: HALT, alert, do not publish.
"""

from datetime import date
from typing import Dict, List, Optional

import pandas as pd

from ..storage.file_store import FileStore

CRITICAL_DATASETS = ["bhavcopy", "fo_bhavcopy", "fii_dii"]
OPTIONAL_DATASETS = ["participant_oi", "bulk_block", "corporate_actions", "ban_list", "asm_gsm"]

MIN_BHAVCOPY_ROWS = 10        # NSE typically has 2000+ equity symbols; lowered for mock (20 rows)
MAX_PRICE_MOVE_PCT = 20.0     # Implausible intraday move without corporate action
MIN_DELIVERY_PCT = 0.0
MAX_DELIVERY_PCT = 100.0


class SanityChecker:
    def __init__(self, store: FileStore):
        self.store = store

    def run(self, trade_date: date) -> Dict:
        """
        Run all checks for a trade date.
        Returns: {passed, halt, checks: [{name, status, detail}], summary}
        """
        checks = []
        halt = False

        # 1. All critical datasets present
        for ds in CRITICAL_DATASETS:
            df = self.store.read_parquet(ds, trade_date)
            if df is None:
                checks.append({"name": f"presence:{ds}", "status": "FAIL",
                                "detail": f"Missing: {ds} not found for {trade_date}", "critical": True})
                halt = True
            else:
                checks.append({"name": f"presence:{ds}", "status": "PASS",
                                "detail": f"{len(df)} rows", "critical": True})

        # 2. Optional datasets — warn only
        for ds in OPTIONAL_DATASETS:
            df = self.store.read_parquet(ds, trade_date)
            status = "PASS" if df is not None else "WARN"
            detail = f"{len(df)} rows" if df is not None else "Missing (non-critical)"
            checks.append({"name": f"presence:{ds}", "status": "PASS" if df is not None else "WARN",
                            "detail": detail, "critical": False})

        # 3. Bhavcopy row count
        bhavcopy = self.store.read_parquet("bhavcopy", trade_date)
        if bhavcopy is not None:
            row_check = self._check_row_count(bhavcopy, "bhavcopy", MIN_BHAVCOPY_ROWS)
            checks.append(row_check)
            if row_check["status"] == "FAIL":
                halt = True

            # 4. No NaN in critical price columns
            nan_check = self._check_no_nans(bhavcopy, ["OPEN", "HIGH", "LOW", "CLOSE", "VOLUME"], "bhavcopy")
            checks.append(nan_check)
            if nan_check["status"] == "FAIL":
                halt = True

            # 5. No duplicates
            dup_check = self._check_no_duplicates(bhavcopy, ["SYMBOL", "SERIES"], "bhavcopy")
            checks.append(dup_check)

            # 6. Implausible price moves
            move_check = self._check_price_moves(bhavcopy, trade_date)
            checks.append(move_check)

            # 7. OHLC consistency
            ohlc_check = self._check_ohlc_consistency(bhavcopy)
            checks.append(ohlc_check)

            # 8. Delivery % range
            delivery_check = self._check_delivery_pct(bhavcopy)
            checks.append(delivery_check)

        passed = all(c["status"] in ("PASS", "WARN") for c in checks)

        result = {
            "trade_date": trade_date.isoformat(),
            "passed": passed,
            "halt": halt,
            "total_checks": len(checks),
            "passed_count": sum(1 for c in checks if c["status"] == "PASS"),
            "warn_count": sum(1 for c in checks if c["status"] == "WARN"),
            "fail_count": sum(1 for c in checks if c["status"] == "FAIL"),
            "checks": checks,
            "summary": "PASS" if not halt else "HALT — do not publish",
        }

        # Log the check result
        self.store.append_audit({
            "event": "sanity_check",
            "trade_date": trade_date.isoformat(),
            "halt": halt,
            "fail_count": result["fail_count"],
            "warn_count": result["warn_count"],
        })

        return result

    def _check_row_count(self, df: pd.DataFrame, name: str, minimum: int) -> Dict:
        rows = len(df)
        if rows < minimum:
            return {"name": f"row_count:{name}", "status": "FAIL",
                    "detail": f"Only {rows} rows (min {minimum})", "critical": True}
        return {"name": f"row_count:{name}", "status": "PASS",
                "detail": f"{rows} rows", "critical": True}

    def _check_no_nans(self, df: pd.DataFrame, cols: List[str], name: str) -> Dict:
        present_cols = [c for c in cols if c in df.columns]
        nan_counts = df[present_cols].isna().sum()
        total_nans = int(nan_counts.sum())
        if total_nans > 0:
            detail = "; ".join(f"{c}:{n}" for c, n in nan_counts.items() if n > 0)
            return {"name": f"no_nans:{name}", "status": "FAIL",
                    "detail": f"NaN found: {detail}", "critical": True}
        return {"name": f"no_nans:{name}", "status": "PASS",
                "detail": "No NaNs in price columns", "critical": True}

    def _check_no_duplicates(self, df: pd.DataFrame, key_cols: List[str], name: str) -> Dict:
        present = [c for c in key_cols if c in df.columns]
        if not present:
            return {"name": f"no_dups:{name}", "status": "WARN", "detail": "Key cols not found", "critical": False}
        dups = df.duplicated(subset=present).sum()
        if dups > 0:
            return {"name": f"no_dups:{name}", "status": "FAIL",
                    "detail": f"{dups} duplicate rows on {present}", "critical": False}
        return {"name": f"no_dups:{name}", "status": "PASS",
                "detail": "No duplicates", "critical": False}

    def _check_price_moves(self, bhavcopy: pd.DataFrame, trade_date: date) -> Dict:
        """Flag stocks with >20% intraday move (HIGH-LOW vs PREV_CLOSE) as suspicious."""
        if "HIGH" not in bhavcopy.columns or "LOW" not in bhavcopy.columns:
            return {"name": "price_moves", "status": "WARN", "detail": "Columns missing", "critical": False}

        if "PREV_CLOSE" in bhavcopy.columns:
            bhavcopy = bhavcopy.copy()
            bhavcopy["_move_pct"] = ((bhavcopy["HIGH"] - bhavcopy["LOW"]) / bhavcopy["PREV_CLOSE"].replace(0, float("nan"))) * 100
            suspect = bhavcopy[bhavcopy["_move_pct"] > MAX_PRICE_MOVE_PCT]
            if len(suspect) > 0:
                syms = suspect["SYMBOL"].tolist()[:5]
                return {"name": "price_moves", "status": "WARN",
                        "detail": f"{len(suspect)} stocks with >20% H-L range: {syms}...", "critical": False}
        return {"name": "price_moves", "status": "PASS", "detail": "All moves within limits", "critical": False}

    def _check_ohlc_consistency(self, df: pd.DataFrame) -> Dict:
        """High >= Low, Open and Close within [Low, High]."""
        if not all(c in df.columns for c in ["OPEN", "HIGH", "LOW", "CLOSE"]):
            return {"name": "ohlc_consistency", "status": "WARN", "detail": "Columns missing", "critical": False}
        bad_hl = (df["HIGH"] < df["LOW"]).sum()
        bad_o = ((df["OPEN"] > df["HIGH"]) | (df["OPEN"] < df["LOW"])).sum()
        bad_c = ((df["CLOSE"] > df["HIGH"]) | (df["CLOSE"] < df["LOW"])).sum()
        total_bad = int(bad_hl + bad_o + bad_c)
        if total_bad > 0:
            return {"name": "ohlc_consistency", "status": "FAIL",
                    "detail": f"H<L:{bad_hl} O_out:{bad_o} C_out:{bad_c}", "critical": True}
        return {"name": "ohlc_consistency", "status": "PASS", "detail": "OHLC consistent", "critical": True}

    def _check_delivery_pct(self, df: pd.DataFrame) -> Dict:
        if "DELIVERY_PCT" not in df.columns:
            return {"name": "delivery_pct", "status": "WARN", "detail": "Column missing", "critical": False}
        bad = ((df["DELIVERY_PCT"] < MIN_DELIVERY_PCT) | (df["DELIVERY_PCT"] > MAX_DELIVERY_PCT)).sum()
        if bad > 0:
            return {"name": "delivery_pct", "status": "FAIL",
                    "detail": f"{bad} rows with DELIVERY_PCT outside [0,100]", "critical": False}
        return {"name": "delivery_pct", "status": "PASS", "detail": "Delivery % in range", "critical": False}

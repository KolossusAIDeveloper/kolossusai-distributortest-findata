"""
Backtest report generator — produces JSON and CSV summaries.

Output files (written to reports/ directory):
  reports/backtest_<symbol>_<start>_<end>.json
  reports/backtest_<symbol>_<start>_<end>_trades.csv
"""

import json
import logging
from datetime import date
from pathlib import Path
from typing import List, Optional

import pandas as pd

from .walk_forward import WindowResult

logger = logging.getLogger(__name__)


def generate_report(
    symbol: str,
    start: date,
    end: date,
    window_results: List[WindowResult],
    out_dir: str = "reports",
) -> dict:
    """
    Generate and save a JSON + CSV report from walk-forward results.

    Returns the full report dict (also saved to disk).
    """
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    stem = f"backtest_{symbol}_{start.isoformat()}_{end.isoformat()}"

    # Aggregate summary
    all_trades = [t for w in window_results for t in w.trades]
    oos_trades = [t for w in window_results if w.window_type == "OOS" for t in w.trades]
    triggered = [t for t in all_trades if t.status not in ("Expired", "Watchlist")]
    triggered_oos = [t for t in oos_trades if t.status not in ("Expired", "Watchlist")]

    def _metrics(trades):
        if not trades:
            return {}
        wins = [t for t in trades if t.pnl_net > 0]
        losses = [t for t in trades if t.pnl_net < 0]
        pnls = [t.pnl_net for t in trades]
        # Max drawdown
        cum = []
        total = 0.0
        for p in pnls:
            total += p
            cum.append(total)
        peak, max_dd = cum[0] if cum else 0, 0.0
        for v in cum:
            if v > peak:
                peak = v
            if peak - v > max_dd:
                max_dd = peak - v

        gross_win = sum(t.pnl_net for t in wins)
        gross_loss = abs(sum(t.pnl_net for t in losses))

        return {
            "n_trades": len(trades),
            "n_wins": len(wins),
            "n_losses": len(losses),
            "win_rate_pct": round(len(wins) / len(trades) * 100, 1) if trades else 0,
            "net_expectancy": round(sum(pnls) / len(pnls), 2) if pnls else 0,
            "total_net_pnl": round(sum(pnls), 2),
            "avg_win": round(gross_win / len(wins), 2) if wins else 0,
            "avg_loss": round(gross_loss / len(losses), 2) if losses else 0,
            "avg_rr": round((gross_win / len(wins)) / (gross_loss / len(losses)), 2)
                      if wins and losses else 0,
            "profit_factor": round(gross_win / gross_loss, 2) if gross_loss > 0 else float("inf"),
            "max_drawdown": round(max_dd, 2),
        }

    report = {
        "symbol": symbol,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "iep_proxy_note": (
            "Historical IEP proxy = 9:15 AM candle open. "
            "In live mode, always use the actual NSE pre-open IEP."
        ),
        "disclaimer": "Paper / Internal mode. Not investment advice.",
        "all_metrics": _metrics(triggered),
        "oos_metrics": _metrics(triggered_oos),
        "windows": [w.summary() for w in window_results],
        "n_expired": sum(1 for t in all_trades if t.status == "Expired"),
        "n_same_candle_ambiguity": sum(1 for t in all_trades if t.same_candle_ambiguity),
    }

    # Save JSON
    json_path = out_path / f"{stem}.json"
    with open(json_path, "w") as f:
        json.dump(report, f, indent=2, default=str)

    # Save trades CSV
    rows = []
    for t in all_trades:
        rows.append({
            "symbol": t.symbol,
            "trade_date": str(t.trade_date),
            "status": t.status,
            "entry_price": t.entry_price,
            "exit_price": t.exit_price,
            "entry_time": t.entry_time,
            "exit_time": t.exit_time,
            "t1_hit": t.t1_hit,
            "pnl_points": t.pnl_points,
            "pnl_pct": t.pnl_pct,
            "pnl_net": t.pnl_net,
            "pnl_net_pct": t.pnl_net_pct,
            "quantity": t.quantity,
            "total_cost": t.cost_detail["total_cost"] if t.cost_detail else None,
            "same_candle_ambiguity": t.same_candle_ambiguity,
            "volume_confirmed": t.volume_confirmed,
            "notes": t.notes,
        })

    if rows:
        csv_path = out_path / f"{stem}_trades.csv"
        pd.DataFrame(rows).to_csv(csv_path, index=False)

    logger.info(f"Report saved: {json_path}")
    return report

"""
Phase 2B — Backtest page.

Runs the event-driven intraday backtest engine using mock candle data
(no live feed required). Shows pivot-based levels, trade-by-trade results,
walk-forward summary, and cost breakdown.
"""

import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).parent.parent))

st.set_page_config(
    page_title="FinData — Backtest",
    page_icon="📈",
    layout="wide",
)

st.title("📈 Phase 2B — Intraday Backtest Engine")
st.caption(
    "Event-driven 5-min candle replay · IEP proxy = 9:15 AM open · "
    "Entry from 9:30 · Expiry 11:00 · Square-off 15:15"
)
st.info(
    "⚠️ **Paper / Internal mode. Not investment advice.** "
    "IEP proxy = 9:15 AM candle open (approximation — in live mode use actual NSE pre-open IEP). "
    "Intraday trading carries a high risk of loss."
)

from findata.data.candle_loader import MockCandleAdapter, CandleLoader
from findata.adapters.mock_adapter import MOCK_SYMBOLS
from findata.backtest.costs import CostConfig
from findata.backtest.engine import BacktestEngine, TipLevels
from findata.backtest.iep_proxy import get_iep_proxy, compute_levels_from_iep
from findata.backtest.walk_forward import WalkForwardHarness
from findata.backtest.report import generate_report

# ── Controls ──────────────────────────────────────────────────────────────────
col1, col2, col3 = st.columns(3)
with col1:
    symbol = st.selectbox("Symbol", MOCK_SYMBOLS, index=0)
with col2:
    history_days = st.slider("History days", 10, 60, 30, help="Days of mock candle history")
with col3:
    n_splits = st.slider("Walk-forward splits", 2, 6, 3)

st.markdown("#### Cost Configuration")
c1, c2, c3, c4 = st.columns(4)
with c1:
    brokerage = st.number_input("Brokerage % (each side)", value=0.03, format="%.4f", step=0.001)
with c2:
    stt = st.number_input("STT % (intraday, sell side)", value=0.025, format="%.4f", step=0.001)
with c3:
    slip_tier = st.selectbox("Liquidity tier", [1, 2, 3],
                              format_func=lambda x: {1: "1 — Nifty 50 (liquid)", 2: "2 — Mid cap", 3: "3 — Small cap"}[x])
with c4:
    capital = st.number_input("Capital (₹)", value=500_000, step=50_000)

atr_default = st.slider("ATR default (₹, used if <15 days history)", 5, 100, 20)

run_btn = st.button("▶ Run Backtest", type="primary")

if run_btn:
    cost_cfg = CostConfig(
        brokerage_pct=brokerage,
        stt_intraday_pct=stt,
    )
    engine = BacktestEngine(cost_cfg=cost_cfg, capital=float(capital))

    with st.spinner(f"Generating {history_days} days of mock candles for {symbol}…"):
        end_date = date(2026, 10, 1) + timedelta(days=history_days - 1)
        start_date = date(2026, 10, 1)

        import tempfile, os
        tmp_dir = tempfile.mkdtemp()
        loader = CandleLoader(adapter=MockCandleAdapter(), base_dir=os.path.join(tmp_dir, "candles"))

        harness = WalkForwardHarness(
            engine=engine,
            candle_loader=loader,
            n_splits=n_splits,
        )
        window_results = harness.run_symbol(symbol, start_date, end_date, atr_default=float(atr_default))
        report = harness.aggregate(window_results)

    # ── Summary metrics ───────────────────────────────────────────────────────
    st.markdown("### Walk-Forward OOS Results")
    m = report.get("oos_metrics", {})
    if not m:
        st.warning("No triggered trades in OOS windows. Try increasing history days or adjusting ATR.")
    else:
        mc1, mc2, mc3, mc4, mc5 = st.columns(5)
        mc1.metric("Win Rate", f"{m.get('win_rate_pct', 0):.1f}%")
        mc2.metric("Net Expectancy", f"₹{m.get('net_expectancy', 0):+.0f}")
        mc3.metric("Avg R:R", f"{m.get('avg_rr', 0):.2f}")
        mc4.metric("Max Drawdown", f"₹{m.get('max_drawdown', 0):.0f}")
        mc5.metric("Profit Factor", f"{m.get('profit_factor', 0):.2f}")

        st.metric("Total Net PnL", f"₹{m.get('total_net_pnl', 0):+,.0f}",
                  delta=f"{m.get('n_wins', 0)}W / {m.get('n_losses', 0)}L of {m.get('n_trades', 0)} triggered")

    # ── Window breakdown table ────────────────────────────────────────────────
    st.markdown("### Window-by-Window Breakdown")
    window_rows = []
    for w in report.get("windows", []):
        window_rows.append({
            "Type": w["window_type"],
            "Start": w["start"],
            "End": w["end"],
            "Triggered": w["n_triggered"],
            "Wins": w["n_wins"],
            "Losses": w["n_losses"],
            "Win %": f"{w['win_rate_pct']:.1f}%",
            "Net Expect (₹)": f"{w['net_expectancy']:+.1f}",
            "Profit Factor": w["profit_factor"],
            "Max DD (₹)": w["max_drawdown"],
            "Total PnL (₹)": f"{w['total_net_pnl']:+,.0f}",
        })
    if window_rows:
        df_windows = pd.DataFrame(window_rows)
        st.dataframe(df_windows, use_container_width=True, hide_index=True)

    # ── All trades table ──────────────────────────────────────────────────────
    st.markdown("### All Trades (IS + OOS)")
    all_trades = [t for w in window_results for t in w.trades]

    if all_trades:
        trade_rows = []
        for t in all_trades:
            status_icon = {
                "Target1Hit": "✅", "SLHit": "🔴", "SquaredOff": "🟡",
                "Expired": "⬜", "Watchlist": "⬜",
            }.get(t.status, "❓")
            trade_rows.append({
                "Date": str(t.trade_date),
                "Status": f"{status_icon} {t.status}",
                "Entry (₹)": t.entry_price,
                "Exit (₹)": t.exit_price,
                "PnL pts": t.pnl_points,
                "Net PnL (₹)": t.pnl_net,
                "Net PnL %": t.pnl_net_pct,
                "T1 Hit": "✅" if t.t1_hit else "",
                "Vol Confirmed": "✅" if t.volume_confirmed else "❌",
                "Ambiguous": "⚠️" if t.same_candle_ambiguity else "",
                "Cost (₹)": t.cost_detail["total_cost"] if t.cost_detail else "—",
                "Notes": t.notes[:60] if t.notes else "",
            })

        df_trades = pd.DataFrame(trade_rows)
        # Colour rows by status
        def _style(row):
            if "Target1Hit" in row["Status"]:
                return ["background-color: rgba(0,200,80,0.08)"] * len(row)
            elif "SLHit" in row["Status"]:
                return ["background-color: rgba(220,0,0,0.08)"] * len(row)
            return [""] * len(row)

        st.dataframe(
            df_trades.style.apply(_style, axis=1),
            use_container_width=True,
            hide_index=True,
        )

        # Cumulative PnL chart
        st.markdown("#### Cumulative Net PnL (triggered trades)")
        triggered_trades = [t for t in all_trades if t.status not in ("Expired", "Watchlist")]
        if triggered_trades:
            cum_pnl = []
            total = 0.0
            for t in triggered_trades:
                total += t.pnl_net
                cum_pnl.append({"trade_n": len(cum_pnl) + 1, "cumulative_net_pnl": round(total, 2)})
            st.line_chart(pd.DataFrame(cum_pnl).set_index("trade_n"))

    # ── Cost breakdown ────────────────────────────────────────────────────────
    st.markdown("### Cost Config Active")
    cost_rows = {
        "Brokerage (each side)": f"{brokerage:.4f}%",
        "STT (intraday, sell)": f"{stt:.4f}%",
        "Exchange txn charges": "0.00345%",
        "GST on brokerage": "18%",
        "Stamp duty (buy side)": "0.003%",
        "SEBI fee": "0.0001%",
        f"Slippage (Tier {slip_tier})": f"{[0.05,0.10,0.15][slip_tier-1]:.2f}%",
    }
    st.table(pd.DataFrame(cost_rows.items(), columns=["Component", "Rate"]))

    # ── IEP proxy disclaimer ──────────────────────────────────────────────────
    st.markdown("---")
    with st.expander("ℹ️ IEP Proxy Limitation"):
        st.markdown("""
**What is used here:** The 9:15 AM candle's `open` price is used as a proxy
for the NSE pre-open Indicative Equilibrium Price (IEP).

**Why:** Historical pre-open IEP files from NSE are not freely available.

**Limitation:** For stocks with significant auction imbalances, the final
pre-open IEP may differ materially from the 9:15 open. The IEP is typically
finalised around 9:08–9:09 AM, slightly before the official open.

**How we validate it:** During shadow mornings (live mode), we record
both the actual NSE IEP and the 9:15 official open every day, then measure
the gap to quantify this approximation error.

**In live mode:** Always use the actual final pre-open IEP from the broker
feed — never this proxy.
        """)

else:
    st.info("Configure parameters above and click **▶ Run Backtest** to simulate.")
    st.markdown("""
**What this engine does:**
- Generates synthetic 5-min candles via the mock adapter (no live data needed)
- Uses 9:15 AM open as the IEP proxy to compute entry/SL/T1/T2 levels
- Replays each day bar-by-bar with the production trade rules:
  - Entry trigger from 9:30 AM with volume confirmation
  - Tip expires at 11:00 AM if not triggered
  - After Target 1: SL trails to entry
  - Same-candle T1+SL ambiguity → assumes SL hit first (conservative)
  - Mandatory square-off at 15:15
- Models brokerage, STT, exchange charges, GST, stamp duty, SEBI fee, slippage
- Walk-forward split prevents look-ahead bias
    """)

st.markdown("---")
st.caption("⚠️ Paper / Internal mode. Not investment advice. Intraday trading carries a high risk of loss.")

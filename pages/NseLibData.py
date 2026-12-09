"""
NSE Live Data via nselib — dynamic symbol lookup
Price/volume history + live option chain, all symbols user-selectable.
Paper / Internal mode. Not investment advice.
"""

import sys, os
_app_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _app_root not in sys.path:
    sys.path.insert(0, _app_root)

import datetime
import streamlit as st

st.set_page_config(page_title="NSE Live Data", page_icon="📈", layout="wide")

st.title("📈 NSE Live Data")
st.caption("Powered by **nselib** · Paper / Internal mode. Not investment advice.")
st.info(
    "⚠️ nselib fetches directly from NSE's unofficial endpoints. "
    "Data may be unavailable during market holidays or if NSE changes their API."
)

# ── nselib import with graceful fallback ─────────────────────────────────────
try:
    from nselib import capital_market, derivatives
    NSELIB_OK = True
except Exception as e:
    NSELIB_OK = False
    NSELIB_ERR = str(e)

if not NSELIB_OK:
    st.error(f"❌ nselib could not be imported: {NSELIB_ERR}")
    st.stop()

st.success("✅ nselib loaded successfully")
st.divider()

# ── Tabs ─────────────────────────────────────────────────────────────────────
tab_hist, tab_chain = st.tabs([
    "📊 Price & Volume History",
    "🔗 Live Option Chain",
])

# ── Tab 1: Price / Volume / Delivery history ─────────────────────────────────
with tab_hist:
    st.subheader("Price, Volume & Deliverable Position Data")
    st.caption(
        "Fetches NSE equity historical data for any symbol. "
        "Data includes open, high, low, close, volume, and delivery percentage."
    )

    col1, col2, col3 = st.columns([2, 1, 1])
    with col1:
        symbol = st.text_input(
            "NSE Symbol",
            value="RELIANCE",
            placeholder="e.g. RELIANCE, INFY, TCS, HDFCBANK",
            help="Enter any NSE-listed equity symbol in CAPS",
        ).strip().upper()
    with col2:
        from_date = st.date_input(
            "From Date",
            value=datetime.date.today() - datetime.timedelta(days=30),
            max_value=datetime.date.today(),
        )
    with col3:
        to_date = st.date_input(
            "To Date",
            value=datetime.date.today(),
            max_value=datetime.date.today(),
        )

    # Validation
    fetch_disabled = not symbol or from_date > to_date

    if fetch_disabled:
        if not symbol:
            st.warning("Enter a symbol to enable the fetch button.")
        elif from_date > to_date:
            st.warning("From Date must be before To Date.")

    if st.button("▶ Fetch History", disabled=fetch_disabled, key="btn_hist", type="primary"):
        fmt_from = from_date.strftime("%d-%m-%Y")
        fmt_to = to_date.strftime("%d-%m-%Y")
        with st.spinner(f"Fetching {symbol} data from NSE ({fmt_from} → {fmt_to})…"):
            try:
                data = capital_market.price_volume_and_deliverable_position_data(
                    symbol=symbol,
                    from_date=fmt_from,
                    to_date=fmt_to,
                )
                if data is None or (hasattr(data, "__len__") and len(data) == 0):
                    st.warning(
                        f"No data returned for **{symbol}** in the selected range. "
                        "Check the symbol and date range."
                    )
                else:
                    st.success(f"✅ {len(data)} rows fetched for **{symbol}**")
                    # Key metrics at the top
                    if hasattr(data, "columns"):
                        close_cols = [c for c in data.columns if "close" in c.lower() or "ltp" in c.lower()]
                        vol_cols = [c for c in data.columns if "volume" in c.lower() or "vol" in c.lower()]
                        if close_cols:
                            latest = data.iloc[0][close_cols[0]]
                            oldest = data.iloc[-1][close_cols[0]]
                            try:
                                chg = ((float(latest) - float(oldest)) / float(oldest)) * 100
                                col_a, col_b, col_c = st.columns(3)
                                col_a.metric("Latest Close", f"₹{float(latest):,.2f}")
                                col_b.metric("Period Open", f"₹{float(oldest):,.2f}")
                                col_c.metric("Period Change", f"{chg:+.2f}%",
                                             delta_color="normal" if chg >= 0 else "inverse")
                            except Exception:
                                pass

                    st.dataframe(data, use_container_width=True, height=400)

                    # CSV download
                    csv = data.to_csv(index=False).encode("utf-8")
                    st.download_button(
                        "⬇ Download CSV",
                        data=csv,
                        file_name=f"{symbol}_{fmt_from}_{fmt_to}.csv",
                        mime="text/csv",
                    )
            except Exception as e:
                st.error(f"❌ Error fetching data for **{symbol}**: {e}")
                st.caption("Common causes: symbol not found on NSE, NSE endpoint unavailable, or date range too large.")

# ── Tab 2: Live Option Chain ──────────────────────────────────────────────────
with tab_chain:
    st.subheader("Live NSE Option Chain")
    st.caption(
        "Fetches the live option chain from NSE. "
        "Available for NIFTY, BANKNIFTY, FINNIFTY, MIDCPNIFTY, and individual F&O stocks."
    )

    col_idx, col_rows = st.columns([2, 1])
    with col_idx:
        index_sym = st.selectbox(
            "Index / Symbol",
            options=["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY",
                     "RELIANCE", "INFY", "TCS", "HDFCBANK", "ICICIBANK",
                     "SBIN", "AXISBANK", "KOTAKBANK", "LT", "ITC"],
            index=0,
            help="Select an index or F&O-eligible stock",
        )
        custom_sym = st.text_input(
            "Or enter any F&O symbol",
            placeholder="e.g. TATAMOTORS, WIPRO",
            help="Overrides the dropdown above if filled",
        ).strip().upper()
        final_sym = custom_sym if custom_sym else index_sym

    with col_rows:
        max_rows = st.number_input(
            "Max rows to display",
            min_value=5,
            max_value=200,
            value=20,
            step=5,
        )

    st.info(f"Will fetch option chain for: **{final_sym}**")

    if st.button("▶ Fetch Option Chain", key="btn_chain", type="primary"):
        with st.spinner(f"Fetching live option chain for **{final_sym}** from NSE…"):
            try:
                chain = derivatives.nse_live_option_chain(final_sym)
                if chain is None or (hasattr(chain, "__len__") and len(chain) == 0):
                    st.warning(
                        f"No option chain data returned for **{final_sym}**. "
                        "Check the symbol and ensure it is F&O-eligible."
                    )
                else:
                    st.success(f"✅ Option chain fetched for **{final_sym}** — {len(chain)} rows")

                    # Summary stats
                    if hasattr(chain, "columns"):
                        oi_cols = [c for c in chain.columns if "oi" in c.lower()]
                        ltp_cols = [c for c in chain.columns if "ltp" in c.lower()]
                        st.caption(f"Columns: {', '.join(chain.columns.tolist())}")

                    display_df = chain.head(int(max_rows))
                    st.dataframe(display_df, use_container_width=True, height=400)

                    # Full download
                    csv = chain.to_csv(index=False).encode("utf-8")
                    st.download_button(
                        "⬇ Download Full Chain CSV",
                        data=csv,
                        file_name=f"option_chain_{final_sym}_{datetime.date.today()}.csv",
                        mime="text/csv",
                    )
            except Exception as e:
                st.error(f"❌ Error fetching option chain for **{final_sym}**: {e}")
                st.caption(
                    "Common causes: NSE endpoint unavailable, symbol not F&O-eligible, "
                    "or market is closed (option chain is live during market hours only)."
                )

st.divider()
st.caption(
    "⚠️ nselib uses NSE's unofficial endpoints which may change without notice. "
    "Data is for internal/paper trading use only. Not investment advice. "
    "Intraday trading carries a high risk of loss."
)

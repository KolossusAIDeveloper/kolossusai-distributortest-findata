"""
Phase 3 — News & Global Signals
Deterministic event tagger + LLM summarizer + US/Global sector mapper.
"""

import sys, os
_app_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _app_root not in sys.path:
    sys.path.insert(0, _app_root)


import streamlit as st
from datetime import date, timedelta

st.set_page_config(page_title="FinData — News & Global", page_icon="🌐", layout="wide")

st.title("🌐 Phase 3 — News & Global Signals")
st.caption("Paper / Internal mode. Not investment advice.")

st.info(
    "**What this page does:**  "
    "Runs the Phase 3 pipeline for any symbol — deterministic event tagging, "
    "optional LLM plain-English summary, and US/Global sector mapping. "
    "These signals feed the **news_events (25%)** and **us_global (20%)** "
    "weights in the composite score alongside the technical/derivatives modules from Phase 2A."
)

# ---------------------------------------------------------------------------
# Sidebar controls
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("Phase 3 controls")

    SYMBOLS = [
        "RELIANCE", "TCS", "HDFCBANK", "INFY", "ICICIBANK",
        "HINDUNILVR", "SBIN", "AXISBANK", "SUNPHARMA", "WIPRO",
        "ONGC", "TATASTEEL", "INDIGO", "MARUTI", "LT",
        "ASIANPAINT", "DRREDDY", "CIPLA", "HINDALCO", "BAJFINANCE",
    ]
    symbol = st.selectbox("Symbol", SYMBOLS, index=0)
    for_date = st.date_input("Date", value=date.today() - timedelta(days=1))

    st.subheader("Sample announcements")
    st.caption("Add mock announcements to test the event tagger.")

    ann_title = st.text_input("Title", value="Q2 FY2025 Financial Results")
    ann_body  = st.text_area("Body", value="Unaudited results for Q2 FY2025. Revenue grew 18% YoY.", height=80)
    ann_source = st.selectbox("Source", ["NSE", "BSE", "NEWS"])

    use_llm = st.checkbox(
        "Use LLM summarizer (requires ANTHROPIC_API_KEY)",
        value=False,
        help="If unchecked, a template-based summary is used."
    )

    run = st.button("▶ Run Phase 3 Pipeline", type="primary", use_container_width=True)

# ---------------------------------------------------------------------------
# Run pipeline
# ---------------------------------------------------------------------------
if run:
    from findata.phase3.pipeline import phase3_pipeline
    from findata.phase3.us_global_mapper import USGlobalMapper
    import os

    if use_llm and not os.environ.get("ANTHROPIC_API_KEY"):
        st.warning("ANTHROPIC_API_KEY not set — falling back to template summary.")

    announcements = []
    if ann_title.strip():
        announcements.append({
            "title": ann_title.strip(),
            "body": ann_body.strip(),
            "source": ann_source,
            "published_at": for_date.isoformat(),
        })

    with st.spinner("Running pipeline…"):
        result = phase3_pipeline(
            symbol=symbol,
            for_date=for_date,
            announcements=announcements,
            feed_data=USGlobalMapper.mock_feed_data(),
        )

    # --- News & Events ---
    st.subheader("📰 News & Events Module (25% weight)")
    ne = result["news_events"]

    col1, col2, col3 = st.columns(3)
    score_val = ne["score"]
    score_display = f"{score_val:+.3f}" if score_val is not None else "VETOED"
    score_color = "🟢" if (score_val or 0) > 0.1 else ("🔴" if (score_val or 0) < -0.1 else "⚪")
    col1.metric("News Score", f"{score_color} {score_display}")
    col2.metric("Vetoed", "YES ⛔" if ne["is_vetoed"] else "No ✅")
    col3.metric("Announcements tagged", len(result["news_events"]["detail"].get("tag_count", ne["detail"].get("tag_count", len(announcements)))))

    if ne["is_vetoed"]:
        st.error(f"**VETO — stock blocked from watchlist.** Reason: {ne['veto_reason']}")

    if ne["tags"]:
        st.write("**Tags detected:**", ", ".join(f"`{t}`" for t in ne["tags"]))

    if ne["summaries"]:
        st.write("**Plain-English summaries:**")
        for i, s in enumerate(ne["summaries"]):
            with st.expander(f"Announcement {i+1}"):
                st.write(s)
                if not ne["llm_used"]:
                    st.caption("Template summary (LLM not active)")
    elif announcements:
        st.caption("No summaries — no announcements provided.")
    else:
        st.caption("No announcements provided. Add one in the sidebar.")

    st.divider()

    # --- US/Global ---
    st.subheader("🌍 US/Global Module (20% weight)")
    ug = result["us_global"]

    col1, col2, col3 = st.columns(3)
    ug_score = ug["score"]
    ug_display = f"{ug_score:+.3f}" if ug_score is not None else "N/A"
    ug_color = "🟢" if (ug_score or 0) > 0.1 else ("🔴" if (ug_score or 0) < -0.1 else "⚪")
    col1.metric("US/Global Score", f"{ug_color} {ug_display}")
    col2.metric("Resolved Sector", ug.get("sector") or "Unknown")
    col3.metric("Data Status", ug["data_status"].upper())

    # Sector heatmap table
    st.write("**All-sector scores (for market heatmap tab):**")
    sector_rows = []
    for s, v in result["us_global"]["sector_scores"].items():
        sc = v["score"]
        bar = "█" * int(abs(sc) * 10)
        direction = "▲" if sc > 0.05 else ("▼" if sc < -0.05 else "—")
        sector_rows.append({
            "Sector": s,
            "Score": f"{sc:+.3f}",
            "Direction": direction,
            "Signals used": v["signals_used"],
            "Bar": bar,
        })
    import pandas as pd
    df = pd.DataFrame(sector_rows).sort_values("Score", ascending=False)
    st.dataframe(df, use_container_width=True, hide_index=True)

    st.divider()

    # --- Full composite ---
    st.subheader("📊 Full 4-Module Composite Score")
    from findata.scoring import score_stock, SCORING_MODULES
    from findata.adapters.mock_adapter import MockAdapter

    adapter = MockAdapter()
    bhavcopy, _ = adapter.fetch_bhavcopy(for_date)
    fo, _        = adapter.fetch_fo_bhavcopy(for_date)
    ban_df, _    = adapter.fetch_ban_list(for_date)
    part_oi, _   = adapter.fetch_participant_oi(for_date)
    fii_dii, _   = adapter.fetch_fii_dii(for_date)

    bh = bhavcopy[bhavcopy["symbol"] == symbol] if bhavcopy is not None and "symbol" in bhavcopy.columns else (bhavcopy.head(5) if bhavcopy is not None else pd.DataFrame())
    ban_list = list(ban_df["symbol"].values) if ban_df is not None and "symbol" in ban_df.columns else []

    data = {
        "bhavcopy_history": bh,
        "fo_bhavcopy": fo if fo is not None else pd.DataFrame(),
        "ban_list": ban_list,
        "participant_oi": part_oi if part_oi is not None else pd.DataFrame(),
        "fii_dii": fii_dii if fii_dii is not None else pd.DataFrame(),
        "announcements": announcements,
        "feed_data": USGlobalMapper.mock_feed_data(),
        "sector_hint": None,
        "for_date": for_date,
    }

    composite_result = score_stock(symbol, data)

    cols = st.columns(5)
    module_labels = {
        "technicals": "Technicals\n30%",
        "derivatives": "Derivatives\n25%",
        "news_events": "News/Events\n25%",
        "us_global": "US/Global\n20%",
        "composite": "COMPOSITE",
    }
    for i, (key, label) in enumerate(module_labels.items()):
        val = composite_result.get(key)
        if val is None:
            display = "N/A"
            delta = None
        else:
            display = f"{val:+.3f}"
            delta = "🟢 Bullish" if val > 0.15 else ("🔴 Bearish" if val < -0.15 else "⚪ Neutral")
        cols[i].metric(label, display, delta=delta)

    st.caption(f"Effective weight: {composite_result['effective_weight']:.2f} / 1.00")

    with st.expander("Full composite JSON (audit detail)"):
        import json
        # Convert non-serialisable objects
        def _safe(o):
            try:
                return float(o)
            except Exception:
                return str(o)
        st.code(json.dumps(composite_result, default=_safe, indent=2), language="json")

    st.divider()
    st.caption(
        "⚠️ Paper / Internal mode. Not investment advice. "
        "Intraday trading carries a high risk of loss. "
        "US/Global feed is mock data; wire FeedManager for live signals."
    )

else:
    st.info("Configure options in the sidebar and click **▶ Run Phase 3 Pipeline**.")
    with st.expander("Phase 3 architecture"):
        st.markdown("""
**Three new modules, all wired into the composite scoring engine:**

| Module | Weight | What it does |
|--------|--------|-------------|
| `EventTagger` | 25% | Deterministic keyword/regex classifier — tags NSE/BSE announcements into 15 categories, sets hard-veto flags for SEBI actions, fraud, auditor exits, defaults, F&O ban |
| `LLMSummarizer` | — | Calls Claude claude-sonnet-4-6 to produce a 2-3 sentence plain-English summary of a filing. The LLM never assigns a score — that is always the tagger's job. Falls back to a template summary if the API key is absent |
| `USGlobalMapper` | 20% | Maps S&P 500, Nasdaq, sector ETFs, ADRs (INFY, WIT, HDB, IBN, RDY), crude, metals, yields, DXY and Asian markets to 12 Indian sectors using a lead-lag correlation table. Produces a [-1, +1] score per sector |

**Veto categories (auto-block from watchlist):**
`veto_sebi_action` · `veto_fraud` · `veto_auditor_exit` · `veto_default` · `veto_ban`

**Positive signal tags:** `order_win` (+0.6) · `rating_change` (+0.3) · `results` (+0.1 — neutral until surprise direction known)

**Sector mapping covers:** IT · Financials · Pharma · Energy · Metals · FMCG · Auto · Realty · Infra · Chemicals · Aviation · Paints
        """)

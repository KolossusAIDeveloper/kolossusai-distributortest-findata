"""
Phase 3 — NSE/BSE Announcements & Event Tagger
Auto-fetches filings each morning and shows tagged results with veto flags.
"""
from __future__ import annotations

import sys, os
_app_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _app_root not in sys.path:
    sys.path.insert(0, _app_root)


import json
from datetime import date, timedelta
from pathlib import Path

import streamlit as st

st.set_page_config(
    page_title="FinData — Announcements",
    page_icon="📢",
    layout="wide",
)

st.title("📢 Announcements & Event Tagger")
st.caption("Paper / Internal mode. Not investment advice.")

st.info(
    "**How it works:** At ~8:10 AM IST the morning pipeline fetches official NSE/BSE corporate "
    "announcements, runs each headline through the deterministic event tagger, and writes tagged "
    "results to the daily state file. This page shows those results. "
    "NSE primary → BSE fallback. Stale-data flag appears if both are unavailable."
)

# ---------------------------------------------------------------------------
# Sidebar controls
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("Controls")
    for_date = st.date_input(
        "Date",
        value=date.today(),
        min_value=date.today() - timedelta(days=30),
        max_value=date.today(),
    )
    force_refetch = st.checkbox("Force re-fetch from NSE/BSE", value=False)
    run_pipeline = st.button("▶ Fetch & Tag Now", type="primary", use_container_width=True)

    st.markdown("---")
    st.caption(
        "The morning_run Prefect flow calls this pipeline automatically at 8:10 AM IST. "
        "Use this button to trigger it manually or re-fetch on demand."
    )

# ---------------------------------------------------------------------------
# Run pipeline or load cache
# ---------------------------------------------------------------------------
result: dict | None = None
tagged_records: list[dict] = []
error_msg: str | None = None

if run_pipeline:
    with st.spinner("Fetching announcements from NSE/BSE and tagging…"):
        try:
            from findata.feeds.announcements_pipeline import run_announcements_pipeline
            result = run_announcements_pipeline(
                for_date=for_date,
                force_refetch=force_refetch,
            )
            tagged_records = result.get("tagged", [])
            st.session_state["ann_result"] = result
            st.session_state["ann_tagged"] = tagged_records
            st.success(
                f"Done — {result['total_fetched']} fetched, "
                f"{result['total_tagged']} tagged, "
                f"{len(result['vetoed_symbols'])} symbols vetoed."
            )
        except Exception as exc:
            error_msg = str(exc)
            st.error(f"Pipeline error: {exc}")
else:
    # Load from session state or cache (no network call)
    if "ann_result" in st.session_state:
        result = st.session_state["ann_result"]
        tagged_records = st.session_state.get("ann_tagged", [])
    else:
        try:
            from findata.feeds.announcements_pipeline import load_tagged
            cached = load_tagged(for_date)
            if cached:
                tagged_records = cached
                result = {
                    "date": for_date.isoformat(),
                    "total_fetched": len(cached),
                    "total_tagged": len(cached),
                    "vetoed_symbols": sorted({r["symbol"] for r in cached if r.get("is_vetoed")}),
                    "stale_data": any(r.get("stale_data") for r in cached),
                    "tagged": cached,
                }
        except Exception as exc:
            error_msg = str(exc)
            st.warning(f"Could not load cache: {exc}")

# ---------------------------------------------------------------------------
# Summary row
# ---------------------------------------------------------------------------
if result:
    stale_badge = " ⚠️ STALE DATA" if result.get("stale_data") else ""
    st.markdown(f"### Results for {result.get('date', 'today')}{stale_badge}")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Fetched", result.get("total_fetched", 0))
    col2.metric("Tagged", result.get("total_tagged", 0))
    col3.metric("Vetoed symbols", len(result.get("vetoed_symbols", [])))
    col4.metric(
        "Data status",
        "⚠️ Stale" if result.get("stale_data") else "✅ Fresh",
    )

    if result.get("vetoed_symbols"):
        st.error(
            f"**Vetoed — BLOCKED from watchlist:** {', '.join(result.get('vetoed_symbols', []))}  \n"
            "These symbols have hard-veto flags (SEBI action, fraud, auditor exit, default, etc.) "
            "and are automatically excluded from today's tip candidates."
        )
elif error_msg:
    st.warning(f"Could not load announcements: {error_msg}")
else:
    st.info(
        f"No cached announcements for {for_date}. "
        "Click **▶ Fetch & Tag Now** to fetch from NSE/BSE."
    )

# ---------------------------------------------------------------------------
# Tagged announcements table
# ---------------------------------------------------------------------------
st.subheader(f"Tagged Announcements — {for_date}")

if tagged_records:
    # Filters
    st.markdown("#### Filter")
    fcol1, fcol2 = st.columns(2)
    with fcol1:
        show_vetoed_only = st.checkbox("Show vetoed only", value=False)
    with fcol2:
        all_tags = sorted({tag for r in tagged_records for tag in r.get("tags", [])})
        tag_filter = st.multiselect("Filter by tag", all_tags, default=[])

    filtered = tagged_records
    if show_vetoed_only:
        filtered = [r for r in filtered if r.get("is_vetoed")]
    if tag_filter:
        filtered = [r for r in filtered if any(t in r.get("tags", []) for t in tag_filter)]

    st.caption(f"Showing {len(filtered)} of {len(tagged_records)} announcements")

    # Render cards
    for rec in filtered:
        symbol = rec.get("symbol") or "—"
        title = rec.get("title") or "—"
        tags = rec.get("tags") or []
        vetoes = rec.get("vetoes") or []
        score = rec.get("score_signal", 0.0)
        is_vetoed = rec.get("is_vetoed", False)
        summary = rec.get("summary") or ""
        source = rec.get("source") or "?"
        stale = rec.get("stale_data", False)

        if is_vetoed:
            badge = "🚫 VETOED"
        elif score >= 0.1:
            badge = "🟢 Bullish signal"
        elif score <= -0.1:
            badge = "🔴 Bearish signal"
        else:
            badge = "⚪ Neutral"

        with st.expander(
            f"**{symbol}** [{source}] — {title[:80]}{'…' if len(title) > 80 else ''}  |  {badge}",
            expanded=is_vetoed,
        ):
            c1, c2, c3 = st.columns([1, 1, 1])
            c1.markdown(f"**Symbol:** `{symbol}`")
            c2.markdown(f"**Source:** {source}")
            c3.markdown(f"**Score signal:** `{score:+.3f}`")

            if tags:
                st.markdown("**Tags:** " + "  ".join(f"`{t}`" for t in tags))
            if vetoes:
                st.error("**Veto flags:** " + "  ".join(f"`{v}`" for v in vetoes))
            if stale:
                st.warning("⚠️ This record was served from stale cache (feed unavailable at fetch time).")

            st.markdown(f"**Summary:**  \n{summary}")

            with st.expander("Raw announcement text"):
                st.text(title + "\n\n" + (rec.get("body") or ""))
else:
    if result and result.get("total_tagged", 0) == 0:
        st.info("No announcements to display for this date.")

# ---------------------------------------------------------------------------
# State file viewer
# ---------------------------------------------------------------------------
st.divider()
with st.expander("🗂️ Daily state file (announcements section)", expanded=False):
    state_path = Path("state") / f"{for_date.isoformat()}.json"
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text())
            ann_state = state.get("announcements", {})
            st.json({
                "total_tagged": ann_state.get("total_tagged"),
                "vetoed_symbols": ann_state.get("vetoed_symbols"),
                "top_3_records": ann_state.get("records", [])[:3],
            })
        except Exception as exc:
            st.warning(f"Could not parse state file: {exc}")
    else:
        st.info("State file not yet created for this date.")

# ---------------------------------------------------------------------------
# Capability gap note
# ---------------------------------------------------------------------------
st.markdown("---")
st.caption(
    "**Capability gap:** NSE's corporate-announcements endpoint is unofficial and unstable. "
    "The BSE fallback is more stable but has different field names. "
    "For production, a paid vendor feed (Refinitiv, TrendLyne, Tickertape API) would be "
    "significantly more reliable. The adapter is designed to be swappable."
)

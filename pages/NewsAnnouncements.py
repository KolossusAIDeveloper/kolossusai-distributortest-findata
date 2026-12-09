"""
NSE/BSE News & Announcements — Auto-Tagger & Veto Feeder
Deterministic event tagging. LLM only writes plain-English summaries.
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
    page_title="News & Announcements | FinData",
    page_icon="📢",
    layout="wide",
)

# ── Banner ──────────────────────────────────────────────────────────────────
st.markdown(
    """
    <div style="background:#1a3a1a;border:1px solid #2d6a2d;border-radius:6px;
                padding:8px 16px;margin-bottom:16px;font-size:0.85rem;color:#7ec87e">
    🔒 <b>Paper / Internal mode — Not investment advice.</b>
    Hard-veto events block stocks automatically. Intraday trading carries a high risk of loss.
    </div>
    """,
    unsafe_allow_html=True,
)

st.title("📢 NSE/BSE News & Announcements")
st.caption(
    "Deterministic rule-based tagging. An LLM only writes plain-English summaries — "
    "it never decides vetoes or scores."
)

# ── Sidebar controls ────────────────────────────────────────────────────────
with st.sidebar:
    st.header("Controls")
    selected_date = st.date_input(
        "Filing date",
        value=date.today(),
        min_value=date.today() - timedelta(days=30),
        max_value=date.today(),
    )
    force_refetch = st.checkbox(
        "Force re-fetch from NSE/BSE",
        value=False,
        help="Bypass cache and re-download from NSE (BSE fallback).",
    )
    show_vetoed_only = st.checkbox("Show vetoed symbols only", value=False)
    st.divider()
    st.caption(
        "Hard-veto tags: regulatory_action · fraud_allegation · "
        "auditor_change · debt_default → symbol blocked from today's watchlist."
    )

# ── Fetch button ─────────────────────────────────────────────────────────────
run_clicked = st.button("▶ Fetch & Tag Now", type="primary")

result: dict | None = None
tagged_records: list[dict] = []
error_msg: str | None = None

if run_clicked:
    with st.spinner("Fetching from NSE (BSE fallback)… tagging…"):
        try:
            from findata.feeds.announcements_pipeline import run_announcements_pipeline
            result = run_announcements_pipeline(
                for_date=selected_date,
                force_refetch=force_refetch,
            )
            tagged_records = result.get("tagged", [])
            st.session_state["ann_result"] = result
            st.session_state["ann_tagged"] = tagged_records
        except Exception as exc:
            error_msg = str(exc)
            st.error(f"Pipeline error: {exc}")
else:
    # Try to load from cache without network call
    if "ann_result" in st.session_state:
        result = st.session_state["ann_result"]
        tagged_records = st.session_state.get("ann_tagged", [])
    else:
        try:
            from findata.feeds.announcements_pipeline import load_tagged
            cached = load_tagged(selected_date)
            if cached:
                tagged_records = cached
                result = {
                    "date": selected_date.isoformat(),
                    "total_fetched": len(cached),
                    "total_tagged": len(cached),
                    "vetoed_symbols": sorted(
                        {r["symbol"] for r in cached if r.get("is_vetoed")}
                    ),
                    "stale_data": any(r.get("stale_data") for r in cached),
                    "tagged": cached,
                }
        except Exception as exc:
            error_msg = str(exc)

# ── Summary tiles ─────────────────────────────────────────────────────────────
if result:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Filings fetched", result.get("total_fetched", 0))
    c2.metric("Filings tagged", result.get("total_tagged", 0))
    vetoed = result.get("vetoed_symbols", [])
    c3.metric("Symbols vetoed 🚫", len(vetoed))
    c4.metric(
        "Data status",
        "⚠️ Stale" if result.get("stale_data") else "✅ Fresh",
    )

    if result.get("stale_data"):
        st.warning("⚠️ Stale data — serving from cache (NSE/BSE feed was unavailable at fetch time).")

    if vetoed:
        st.error(
            f"🚫 **{len(vetoed)} symbol(s) blocked** from today's watchlist: "
            + ", ".join(f"`{s}`" for s in sorted(vetoed))
        )
    else:
        st.success("✅ No hard-veto events detected — no symbols blocked by news today.")

    st.divider()
elif error_msg:
    st.warning(f"Could not load announcements: {error_msg}")
else:
    st.info(
        f"No cached announcements for {selected_date}. "
        "Click **▶ Fetch & Tag Now** to fetch from NSE/BSE."
    )

# ── Tagged filings ────────────────────────────────────────────────────────────
st.subheader(f"Tagged Filings — {selected_date}")

if tagged_records:
    # Apply filter
    display = tagged_records
    if show_vetoed_only:
        display = [r for r in display if r.get("is_vetoed")]

    # Filters row
    all_tags = sorted({t for r in tagged_records for t in r.get("tags", [])})
    tag_filter = st.multiselect("Filter by tag", all_tags, default=[])
    if tag_filter:
        display = [r for r in display if any(t in r.get("tags", []) for t in tag_filter)]

    # Sort: vetoed first
    display = sorted(display, key=lambda r: (0 if r.get("is_vetoed") else 1, r.get("symbol", "")))

    st.caption(f"Showing {len(display)} of {len(tagged_records)} announcements")

    TAG_COLOURS = {
        "regulatory_action": "🔴", "fraud_allegation": "🔴",
        "auditor_change": "🔴", "debt_default": "🔴",
        "results": "🔵", "order_win": "🟢",
        "rating_change": "🟡", "management_change": "🟠",
        "corporate_action": "⚪", "board_meeting": "⚪", "general": "⚪",
    }

    for rec in display:
        sym = rec.get("symbol") or "—"
        tags = rec.get("tags") or []
        vetoes = rec.get("vetoes") or []
        is_vetoed = rec.get("is_vetoed", False)
        score = rec.get("score_signal", 0.0)
        title = rec.get("title") or ""
        summary = rec.get("summary") or title
        source = rec.get("source") or "NSE"
        stale = rec.get("stale_data", False)

        prefix = "🚫 " if is_vetoed else ""
        badge = "🔴 VETOED" if is_vetoed else ("🟢" if score >= 0.1 else ("🔴" if score <= -0.1 else "⚪"))

        with st.expander(
            f"{prefix}**{sym}** [{source}] — {title[:80]}{'…' if len(title) > 80 else ''}  |  {badge}",
            expanded=is_vetoed,
        ):
            col_a, col_b, col_c = st.columns([1, 2, 2])
            col_a.metric("Score signal", f"{score:+.3f}")
            col_b.markdown("**Tags:** " + " ".join(f"{TAG_COLOURS.get(t,'⚪')} `{t}`" for t in tags))
            if vetoes:
                col_c.markdown("**Vetoes:** " + " ".join(f"🚫 `{v}`" for v in vetoes))
            if stale:
                st.warning("⚠️ This record is from stale cache.")
            st.markdown(f"**Summary:** {summary}")
            st.caption(
                f"Source: {source} | "
                f"Fetched: {rec.get('fetched_utc', '—')[:19]} UTC"
            )
else:
    if not error_msg and not result:
        pass  # already showed info message above
    elif result and result.get("total_tagged", 0) == 0:
        st.info("No announcements to display for this date.")

# ── State file viewer ──────────────────────────────────────────────────────────
st.divider()
with st.expander("📋 Daily State File — news veto section"):
    state_path = Path("state") / f"{selected_date.isoformat()}.json"
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text())
            news_vetoes = state.get("news_vetoed_symbols", [])
            master_vetoes = state.get("vetoed_symbols", [])

            st.markdown("**`news_vetoed_symbols`** (set by this pipeline):")
            if news_vetoes:
                st.code(json.dumps(news_vetoes, indent=2))
            else:
                st.write("_(empty — no hard-veto events found)_")

            st.markdown("**`vetoed_symbols`** (master veto set for the day):")
            if master_vetoes:
                st.code(json.dumps(master_vetoes, indent=2))
            else:
                st.write("_(empty)_")
        except Exception as exc:
            st.error(f"Could not read state file: {exc}")
    else:
        st.info(
            f"State file `{state_path}` does not exist yet. "
            "It is created on the first pipeline run for this date."
        )

# ── Taxonomy reference ─────────────────────────────────────────────────────────
st.divider()
with st.expander("📚 Event Tag Taxonomy & Veto Rules"):
    st.markdown("""
| Tag | Triggers veto? | Veto flag |
|-----|---------------|-----------|
| `results` | No | — |
| `order_win` | No | — |
| `block_deal` | No | — |
| `rating_change` | No | — |
| `management_change` | No | — |
| `corporate_action` | No | — |
| `board_meeting` | No | — |
| `agm_egm` | No | — |
| `insider_trade` | No | — |
| `pledge_change` | No | — |
| `regulatory_action` | **YES** | `veto_sebi_action` |
| `auditor_change` | **YES** | `veto_auditor_exit` |
| `debt_default` | **YES** | `veto_default` |
| `fraud_allegation` | **YES** | `veto_fraud` |

Veto rules are **deterministic** — no LLM is involved.
The LLM (if `ANTHROPIC_API_KEY` is set) only writes the plain-English summary field.
    """)

# ── Capability gap ─────────────────────────────────────────────────────────────
st.caption(
    "**Note:** NSE's announcements endpoint is unofficial and unstable. "
    "BSE fallback is used automatically when NSE fails. "
    "For production, a paid vendor feed (Refinitiv, TrendLyne, Tickertape) is recommended."
)

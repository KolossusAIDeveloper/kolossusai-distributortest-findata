"""
Phase 3 — NSE/BSE Auto-Tagged Announcements & Veto Feeder (12_NewsAnnouncements).

Shows today's corporate filings tagged by the deterministic event tagger.
Symbols with hard-veto events are highlighted and automatically excluded from
the morning pipeline candidate list via the daily JSON state file.

Paper / Internal mode banner shown on all outputs.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

import streamlit as st

st.set_page_config(
    page_title="News & Announcements | FinData",
    page_icon="📢",
    layout="wide",
)

# ── Banner ─────────────────────────────────────────────────────────────────────
st.markdown(
    """
    <div style="background:#1a3a1a;border:1px solid #2d6a2d;border-radius:6px;
                padding:8px 16px;margin-bottom:16px;font-size:0.85rem;color:#7ec87e">
    🔒 <b>Paper / Internal mode — Not investment advice.</b>
    News signals are for informational use only. Hard-veto events block stocks automatically.
    </div>
    """,
    unsafe_allow_html=True,
)

st.title("📢 NSE/BSE Announcements — Auto-Tagger & Veto Feeder")
st.caption(
    "Deterministic rule-based tagging. An LLM only writes plain-English summaries — "
    "it never decides vetoes or scores."
)

# ── Sidebar ────────────────────────────────────────────────────────────────────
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
        help="Bypass cache and re-download filings from NSE primary (BSE fallback).",
    )
    show_all_tags = st.checkbox("Show all tag types (incl. neutral)", value=True)
    st.divider()
    st.caption(
        "Hard-veto tags: regulatory_action, fraud_allegation, "
        "auditor_change, debt_default → symbol blocked from today's watchlist."
    )

# ── Veto feeder ────────────────────────────────────────────────────────────────
@st.cache_resource
def _get_feeder():
    from findata.news.veto_feeder import VetoFeeder
    return VetoFeeder(state_dir="state", announcements_dir="data/announcements")


feeder = _get_feeder()

# ── Run button ─────────────────────────────────────────────────────────────────
col_btn, col_status = st.columns([2, 5])
with col_btn:
    run_clicked = st.button(
        "▶ Fetch & Tag Now",
        type="primary",
        help="Fetch today's NSE/BSE filings and run the event tagger.",
    )

result = None
if run_clicked:
    with st.spinner("Fetching from NSE (BSE fallback)… tagging…"):
        try:
            result = feeder.run(
                trade_date=selected_date,
                force_refetch=force_refetch,
            )
            st.session_state["last_ann_result"] = result
        except Exception as exc:
            st.error(f"Pipeline error: {exc}")
            result = None
elif "last_ann_result" in st.session_state:
    result = st.session_state["last_ann_result"]

# ── Summary tiles ──────────────────────────────────────────────────────────────
if result:
    stale_warn = "⚠️ STALE — serving cached data" if result.get("stale_data") else ""

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Filings fetched", result["total_fetched"])
    c2.metric("Filings tagged", result["total_tagged"])
    vetoed = result["vetoed_symbols"]
    c3.metric("Symbols vetoed 🚫", len(vetoed), delta=None)
    c4.metric("Date", str(result["date"]))

    if stale_warn:
        st.warning(stale_warn)

    if vetoed:
        st.error(
            f"🚫 **{len(vetoed)} symbol(s) blocked** from today's watchlist by hard-veto events: "
            + ", ".join(f"`{s}`" for s in sorted(vetoed))
        )
    else:
        st.success("✅ No hard-veto events detected — no symbols blocked by news today.")

    st.caption(
        f"These symbols are written to `state/{result['date']}.json` under "
        "`news_vetoed_symbols` and merged into the master `vetoed_symbols` key."
    )

    st.divider()

# ── Tagged filings table ───────────────────────────────────────────────────────
st.subheader(f"Tagged Filings — {selected_date}")

try:
    tagged = feeder.get_tagged_announcements(selected_date)
except Exception as exc:
    tagged = []
    st.warning(f"Could not load cached tagged filings: {exc}")

if not tagged:
    st.info(
        "No tagged announcements in cache for this date. "
        "Click **▶ Fetch & Tag Now** to run the pipeline."
    )
else:
    # Filter
    if not show_all_tags:
        HARD_VETO_TAGS = {
            "regulatory_action", "fraud_allegation",
            "auditor_change", "debt_default",
        }
        tagged = [
            r for r in tagged
            if any(t in HARD_VETO_TAGS for t in r.get("tags", []))
        ]

    # Sort: vetoed first, then by symbol
    tagged_sorted = sorted(
        tagged,
        key=lambda r: (0 if r.get("is_vetoed") else 1, r.get("symbol", "")),
    )

    # Tag badge colours
    TAG_COLOURS = {
        "regulatory_action": "🔴",
        "fraud_allegation": "🔴",
        "auditor_change": "🔴",
        "debt_default": "🔴",
        "results": "🔵",
        "order_win": "🟢",
        "rating_change": "🟡",
        "management_change": "🟠",
        "corporate_action": "⚪",
        "board_meeting": "⚪",
        "general": "⚪",
    }

    for rec in tagged_sorted:
        sym = rec.get("symbol") or "—"
        tags = rec.get("tags") or []
        vetoes = rec.get("vetoes") or []
        is_vetoed = rec.get("is_vetoed", False)
        score = rec.get("score_signal", 0.0)
        title = rec.get("title") or ""
        summary = rec.get("summary") or title
        source = rec.get("source") or "NSE"

        tag_badges = " ".join(
            f"{TAG_COLOURS.get(t, '⚪')}`{t}`" for t in tags
        )
        veto_badges = " ".join(f"🚫`{v}`" for v in vetoes) if vetoes else ""
        score_str = f"{score:+.2f}"
        border_colour = "#8b0000" if is_vetoed else "#1a3a1a"

        with st.expander(
            f"{'🚫 ' if is_vetoed else ''}**{sym}** — {title[:80]}",
            expanded=is_vetoed,
        ):
            col_a, col_b, col_c = st.columns([1, 2, 2])
            col_a.metric("Score signal", score_str)
            col_b.markdown(f"**Tags:** {tag_badges}")
            if veto_badges:
                col_c.markdown(f"**Vetoes:** {veto_badges}")

            st.markdown(f"**Summary:** {summary}")
            st.caption(
                f"Source: {source} | "
                f"Fetched: {rec.get('fetched_utc', '—')[:19]} UTC | "
                f"Stale: {rec.get('stale_data', False)}"
            )

# ── State file viewer ──────────────────────────────────────────────────────────
st.divider()
with st.expander("📋 Daily State File — news veto section"):
    state_path = Path("state") / f"{selected_date.isoformat()}.json"
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text())
            news_vetoes = state.get("news_vetoed_symbols", [])
            master_vetoes = state.get("vetoed_symbols", [])
            ann_summary = state.get("announcements_summary", {})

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

            if ann_summary:
                st.markdown("**`announcements_summary`:**")
                st.json(ann_summary)
        except Exception as exc:
            st.error(f"Could not read state file: {exc}")
    else:
        st.info(
            f"State file `{state_path}` does not exist yet. "
            "It is created on the first pipeline run for this date."
        )

# ── Veto taxonomy reference ────────────────────────────────────────────────────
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

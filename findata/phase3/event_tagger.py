"""
Deterministic Event Tagger — Phase 3.

Classifies official NSE/BSE announcements into typed categories using
keyword/pattern matching.  An LLM is never used here; this module is
100% rule-based so every tagging decision is reproducible and auditable.

Tag taxonomy
------------
  results             — quarterly / annual financial results
  order_win           — new order / contract win announcement
  block_deal          — bulk / block deal reported
  regulatory_action   — SEBI / court / enforcement action
  rating_change       — credit or analyst rating upgrade / downgrade
  management_change   — CEO / CFO / director appointment or resignation
  auditor_change      — auditor appointment, resignation, or qualified opinion
  corporate_action    — dividend, bonus, split, rights, buyback, merger, demerger
  board_meeting       — board meeting notice
  agm_egm             — AGM / EGM notice or outcome
  insider_trade       — promoter / insider trade disclosure
  pledge_change       — promoter pledge creation or invocation
  debt_default        — payment default, NPA classification, credit event
  fraud_allegation    — fraud, forensic audit, whistleblower disclosure
  general             — anything that does not match a specific category

Hard-veto flags
---------------
  veto_sebi_action    — SEBI order, adjudication, or investigation
  veto_fraud          — fraud allegation, forensic audit
  veto_auditor_exit   — auditor resignation or qualified / adverse opinion
  veto_default        — payment default or NPA
  veto_results_today  — results scheduled today or tomorrow (calendar uncertainty)
  veto_ban            — stock on F&O ban list

A veto flag on any announcement removes the stock from today's watchlist
regardless of score.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional


# ---------------------------------------------------------------------------
# Pattern library
# ---------------------------------------------------------------------------

_PATTERNS: dict[str, list[str]] = {
    "results": [
        r"\bfinancial results?\b",
        r"\bquarterly results?\b",
        r"\bq[1-4]\s*fy\d{2,4}\b",
        r"\bunaudited results?\b",
        r"\baudited results?\b",
        r"\bannual results?\b",
        r"\bstatement of.*results?\b",
    ],
    "order_win": [
        r"\border\s+win\b",
        r"\bnew\s+order\b",
        r"\bcontract\s+awarded?\b",
        r"\bwork\s+order\b",
        r"\bletter\s+of\s+(award|intent|acceptance)\b",
        r"\bpurchase\s+order\b",
        r"\bsecured?\s+order\b",
    ],
    "block_deal": [
        r"\bblock\s+deal\b",
        r"\bbulk\s+deal\b",
        r"\bopen\s+market\s+sale\b",
        r"\boffload(ed|ing)?\b.*\bshares?\b",
    ],
    "regulatory_action": [
        r"\bsebi\s+order\b",
        r"\bsebi\s+notice\b",
        r"\bshow[\s-]?cause[\s-]?notice\b",
        r"\bshowcause\s+notice\b",
        r"\badjudication\s+order\b",
        r"\benforcemen[t]?\s+action\b",
        r"\bcourt\s+order\b",
        r"\bhigh\s+court\b",
        r"\bsupreme\s+court\b",
        r"\bnational\s+company\s+law\b",
        r"\bnclt\b",
        r"\bnclt\b",
        r"\bed\s+attachment\b",
        r"\benforcement\s+directorate\b",
        r"\bcbi\s+raid\b",
        r"\bincome\s+tax\s+(raid|survey|notice|demand)\b",
    ],
    "rating_change": [
        r"\brating\s+(upgrade|downgrade|affirm|revised|watch|outlook)\b",
        r"\b(crisil|icra|care|fitch|moody|s&p)\s+(upgrades?|downgrades?|affirms?|assigns?)\b",
        r"\brating\s+action\b",
        r"\bcredit\s+watch\b",
    ],
    "management_change": [
        r"\bappointment\s+of\s+(ceo|cfo|coo|cto|md|director|chairman)\b",
        r"\b(ceo|cfo|coo|md|director|chairman)\s+(resigns?|resignation|steps?\s+down|retires?)\b",
        r"\bchange\s+in\s+directorate?\b",
        r"\bboard\s+reconstitution\b",
        r"\bchange\s+in\s+key\s+managerial\b",
        r"\bkmp\s+(appoint|resign|change)\b",
    ],
    "auditor_change": [
        r"\bstatutory\s+auditor\b",
        r"\bauditor\s+(appoint|resign|reappoint|change|exit)\b",
        r"\bqualified\s+opinion\b",
        r"\badverse\s+opinion\b",
        r"\bmodified\s+opinion\b",
        r"\bdisclaimer\s+of\s+opinion\b",
        r"\bauditor.{0,30}going\s+concern\b",
    ],
    "corporate_action": [
        r"\bdividend\b",
        r"\bbonus\s+(shares?|issue)\b",
        r"\bstock\s+split\b",
        r"\bshare\s+split\b",
        r"\brights\s+issue\b",
        r"\bbuyback\b",
        r"\bopen\s+offer\b",
        r"\bmerger\b",
        r"\bdemerger\b",
        r"\bamalgamation\b",
        r"\bscheme\s+of\s+arrangement\b",
        r"\brecord\s+date\b",
        r"\bex.?date\b",
    ],
    "board_meeting": [
        r"\bboard\s+meeting\b",
        r"\bmeeting\s+of\s+(the\s+)?board\b",
        r"\bboard\s+of\s+directors.{0,30}meeting\b",
    ],
    "agm_egm": [
        r"\bannual\s+general\s+meeting\b",
        r"\bextra.?ordinary\s+general\s+meeting\b",
        r"\bagm\b",
        r"\begm\b",
        r"\bpostal\s+ballot\b",
    ],
    "insider_trade": [
        r"\binsider\s+trad(e|ing)\b",
        r"\bsast\s+regulation\b",
        r"\bpromoter.{0,30}(purchase|sale|acquisition|disposal)\b",
        r"\bregulation\s+13\b",
        r"\bregulation\s+29\b",
    ],
    "pledge_change": [
        r"\bpledge\b",
        r"\bpledging\b",
        r"\bhypothecation\b",
        r"\blien\s+on\s+shares?\b",
    ],
    "debt_default": [
        r"\bpayment\s+default\b",
        r"\bdebt\s+default\b",
        r"\bnpa\b",
        r"\bnon.performing\s+asset\b",
        r"\binsolvency\b",
        r"\bnclt\s+admission\b",
        r"\bcorporate\s+insolvency\b",
        r"\bods\b.*\bdefault\b",
        r"\bdelayed\s+payment\b",
    ],
    "fraud_allegation": [
        r"\bfraudul?\w*\b",
        r"\bforensic\s+audit\b",
        r"\bwhistleblower\b",
        r"\bembezzlement\b",
        r"\bmisappropriation\b",
        r"\bfalsification\b",
        r"\baccounting\s+irregularit",
    ],
}

# Map tag → veto flag (if the tag fires, also set this veto)
_TAG_TO_VETO: dict[str, str] = {
    "regulatory_action": "veto_sebi_action",
    "fraud_allegation":  "veto_fraud",
    "auditor_change":    "veto_auditor_exit",
    "debt_default":      "veto_default",
}

# Compile all patterns once
_COMPILED: dict[str, list[re.Pattern]] = {
    tag: [re.compile(p, re.IGNORECASE) for p in patterns]
    for tag, patterns in _PATTERNS.items()
}


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class TaggedAnnouncement:
    raw_title: str
    raw_body: str
    source: str                        # "NSE" | "BSE" | "news"
    published_at: Optional[str]        # ISO-8601 string or None
    tags: List[str] = field(default_factory=list)
    veto_flags: List[str] = field(default_factory=list)
    matched_patterns: List[str] = field(default_factory=list)   # for audit


@dataclass
class EventTagResult:
    symbol: str
    date: str
    announcements: List[TaggedAnnouncement]
    aggregate_tags: List[str]
    veto_flags: List[str]              # union of all announcement vetoes
    is_vetoed: bool
    veto_reason: Optional[str]
    score_signal: float                # -1 to +1 (before news weight applied)
    score_detail: dict


# ---------------------------------------------------------------------------
# Tagger
# ---------------------------------------------------------------------------

class EventTagger:
    """
    Deterministic event tagger.  Tag a list of raw announcements for a symbol.
    """

    def tag_announcement(
        self,
        title: str,
        body: str,
        source: str = "NSE",
        published_at: Optional[str] = None,
    ) -> TaggedAnnouncement:
        text = f"{title} {body}"
        tags: list[str] = []
        vetoes: list[str] = []
        matched: list[str] = []

        for tag, patterns in _COMPILED.items():
            for pat in patterns:
                if pat.search(text):
                    if tag not in tags:
                        tags.append(tag)
                    matched.append(f"{tag}:{pat.pattern}")
                    break  # one match per tag is enough

        for tag in tags:
            veto = _TAG_TO_VETO.get(tag)
            if veto and veto not in vetoes:
                vetoes.append(veto)

        if not tags:
            tags = ["general"]

        return TaggedAnnouncement(
            raw_title=title,
            raw_body=body[:500],       # truncate for storage efficiency
            source=source,
            published_at=published_at,
            tags=tags,
            veto_flags=vetoes,
            matched_patterns=matched,
        )

    def tag_symbol(
        self,
        symbol: str,
        announcements: list[dict],
        for_date: Optional[date] = None,
        ban_list: Optional[list[str]] = None,
    ) -> EventTagResult:
        """
        Tag all announcements for a symbol and produce an aggregate result.

        Each announcement dict must have:
          title: str
          body: str  (may be empty)
          source: str
          published_at: str | None

        Optional extra vetoes supplied via ban_list (F&O ban).
        """
        date_str = for_date.isoformat() if for_date else ""
        tagged: list[TaggedAnnouncement] = []

        for ann in announcements:
            ta = self.tag_announcement(
                title=ann.get("title", ""),
                body=ann.get("body", ""),
                source=ann.get("source", "NSE"),
                published_at=ann.get("published_at"),
            )
            tagged.append(ta)

        # Aggregate
        all_tags: list[str] = []
        all_vetoes: list[str] = []
        for ta in tagged:
            for t in ta.tags:
                if t not in all_tags:
                    all_tags.append(t)
            for v in ta.veto_flags:
                if v not in all_vetoes:
                    all_vetoes.append(v)

        # F&O ban veto
        if ban_list and symbol in ban_list:
            if "veto_ban" not in all_vetoes:
                all_vetoes.append("veto_ban")

        is_vetoed = len(all_vetoes) > 0
        veto_reason = "; ".join(all_vetoes) if is_vetoed else None

        # Score signal: simple rule-based
        signal = self._compute_signal(all_tags, all_vetoes)

        return EventTagResult(
            symbol=symbol,
            date=date_str,
            announcements=tagged,
            aggregate_tags=all_tags,
            veto_flags=all_vetoes,
            is_vetoed=is_vetoed,
            veto_reason=veto_reason,
            score_signal=signal,
            score_detail={
                "tag_count": len(tagged),
                "tags": all_tags,
                "vetoes": all_vetoes,
            },
        )

    @staticmethod
    def _compute_signal(tags: list[str], vetoes: list[str]) -> float:
        """
        Rule-based directional signal in [-1, +1].
        Positive tags increase it; negative tags decrease it.
        Any veto returns -1.0.
        """
        if vetoes:
            return -1.0

        POSITIVE = {
            "order_win": +0.6,
            "rating_change": +0.3,   # fine-grained direction handled by LLM summary later
            "results": +0.1,         # neutral until surprise direction is known
        }
        NEGATIVE = {
            "regulatory_action": -0.8,
            "fraud_allegation": -1.0,
            "auditor_change": -0.7,
            "debt_default": -0.9,
            "management_change": -0.2,
        }
        NEUTRAL = {"corporate_action", "board_meeting", "agm_egm",
                   "insider_trade", "pledge_change", "block_deal", "general"}

        signal = 0.0
        for tag in tags:
            if tag in POSITIVE:
                signal += POSITIVE[tag]
            elif tag in NEGATIVE:
                signal += NEGATIVE[tag]
            # neutral tags don't move the signal

        return max(-1.0, min(1.0, signal))

"""
LLM Plain-English Summarizer — Phase 3.

Uses Claude (claude-sonnet-4-6) via the Anthropic API to produce a 2-3
sentence plain-English summary of a corporate filing or announcement.

CONSTRAINTS (enforced via system prompt):
  - The LLM MUST NOT assign a score, recommendation, or investment opinion.
  - The LLM MUST NOT use words like "buy", "sell", "invest", "guaranteed",
    "sure-shot", or any directional trading suggestion.
  - The LLM only summarises WHAT happened — the deterministic tagger
    and scoring engine decide the signal.

The summarizer is optional: if ANTHROPIC_API_KEY is not set, it falls
back gracefully to a template-based summary and sets `llm_used=False`.

Caching: summaries are cached in the daily JSON state file so the same
filing is not re-summarized on every run.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from typing import Optional


@dataclass
class SummaryResult:
    filing_hash: str          # SHA-256[:12] of title+body, used as cache key
    summary: str              # 2-3 sentence plain-English summary
    llm_used: bool            # True if Anthropic API was called
    model: Optional[str]      # Model name if LLM was used
    cached: bool              # True if retrieved from cache


_SYSTEM_PROMPT = """You are a neutral financial analyst assistant summarising
official stock exchange announcements for internal research use.

Your ONLY job is to summarise what happened in 2-3 clear, plain-English
sentences. Write for a reader who has not read the original filing.

STRICT RULES — follow every one:
1. Do NOT suggest buying, selling, or taking any position in any security.
2. Do NOT use words like: buy, sell, invest, guaranteed, sure-shot, no-loss,
   recommend, advice, should, must (when directed at trading decisions).
3. Do NOT assign a score, rating, or directional signal.
4. State only factual information present in the announcement.
5. If the announcement is ambiguous, say so neutrally.
6. Keep the summary under 60 words.
7. End with one sentence noting the potential business significance (factual
   only — revenue impact, regulatory risk, operational change, etc.)."""


def _filing_hash(title: str, body: str) -> str:
    return hashlib.sha256(f"{title}\n{body}".encode()).hexdigest()[:12]


def _template_summary(title: str, body: str, tags: list[str]) -> str:
    """Fallback deterministic summary when LLM is unavailable."""
    tag_str = ", ".join(tags) if tags else "general announcement"
    snippet = body[:200].strip() if body else title
    # Remove newlines for a clean single paragraph
    snippet = " ".join(snippet.split())
    return (
        f"[Auto-summary — LLM unavailable] "
        f"This is a {tag_str} announcement. "
        f'Excerpt: "{snippet}". '
        f"Full filing should be reviewed for details."
    )


class LLMSummarizer:
    """
    Summarize a corporate filing in plain English.

    Usage:
        summarizer = LLMSummarizer()
        result = summarizer.summarize(title, body, tags, cache=state_dict)
    """

    def __init__(self) -> None:
        self._api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        self._client = None
        if self._api_key:
            try:
                import anthropic
                self._client = anthropic.Anthropic(api_key=self._api_key)
            except ImportError:
                pass   # anthropic package not installed — use fallback

    def summarize(
        self,
        title: str,
        body: str,
        tags: list[str],
        cache: Optional[dict] = None,
    ) -> SummaryResult:
        """
        Summarize one filing.  `cache` is a mutable dict keyed by filing_hash;
        if provided, the result is read from / written to it.
        """
        fhash = _filing_hash(title, body)

        # Check cache first
        if cache is not None and fhash in cache:
            cached_text = cache[fhash]
            return SummaryResult(
                filing_hash=fhash,
                summary=cached_text,
                llm_used=False,
                model=None,
                cached=True,
            )

        if self._client is None:
            summary = _template_summary(title, body, tags)
            result = SummaryResult(
                filing_hash=fhash,
                summary=summary,
                llm_used=False,
                model=None,
                cached=False,
            )
        else:
            user_content = (
                f"**Announcement title:** {title}\n\n"
                f"**Body:**\n{body[:2000] if body else '(no body provided)'}\n\n"
                f"**Pre-classified tags:** {', '.join(tags) if tags else 'general'}\n\n"
                "Please provide the 2-3 sentence plain-English summary."
            )
            try:
                response = self._client.messages.create(
                    model="claude-sonnet-4-6",
                    max_tokens=200,
                    system=_SYSTEM_PROMPT,
                    messages=[{"role": "user", "content": user_content}],
                )
                summary = response.content[0].text.strip()
                llm_used = True
                model = "claude-sonnet-4-6"
            except Exception as e:
                summary = _template_summary(title, body, tags)
                summary += f" [LLM error: {type(e).__name__}]"
                llm_used = False
                model = None

            result = SummaryResult(
                filing_hash=fhash,
                summary=summary,
                llm_used=llm_used,
                model=model,
                cached=False,
            )

        # Write to cache
        if cache is not None:
            cache[fhash] = result.summary

        return result

    def summarize_batch(
        self,
        filings: list[dict],
        cache: Optional[dict] = None,
    ) -> list[SummaryResult]:
        """
        Summarize a list of filings.
        Each dict: {title, body, tags}.
        """
        results = []
        for f in filings:
            r = self.summarize(
                title=f.get("title", ""),
                body=f.get("body", ""),
                tags=f.get("tags", []),
                cache=cache,
            )
            results.append(r)
        return results

"""
Risk engine — Phase 5.

Aggregates module scores, applies regime filter + agreement rule,
generates tip candidates, enforces daily cap and auto-pause.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field, asdict
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Module weights (must sum to 1.0)
MODULE_WEIGHTS = {
    "news":        0.25,
    "global":      0.20,
    "derivatives": 0.25,
    "technical":   0.30,
}

# Min modules that must agree (score > 0) for a tip
AGREEMENT_MIN = 3
HIGH_CONFIDENCE_MIN = 4

DAILY_TIP_CAP = 8
DAILY_TIP_FLOOR = 5

# Rolling expectancy auto-pause threshold (net points per trade)
EXPECTANCY_PAUSE_THRESHOLD = -500.0
EXPECTANCY_WINDOW_DAYS = 30


@dataclass
class TipCandidate:
    """A stock that passed scoring and quality gate — candidate for the watchlist."""
    symbol: str
    composite_score: float          # -1 to +1
    module_scores: Dict[str, float] # each module's raw score
    modules_agreeing: int           # count of modules with score > 0
    confidence: str                 # "High" / "Medium" / "Watchlist only"
    quality_status: str             # "Pass" / "Caution" / "Block"
    quality_score: int              # 0-100
    bias: str                       # "Bullish" / "Bearish" / "Neutral"
    reason: str                     # plain-language reason
    invalid_if: str                 # what invalidates this idea
    next_event: str                 # next scheduled corporate event
    regime_ok: bool                 # passed regime filter
    avoid: bool                     # True → goes to "Avoid today" list


@dataclass
class GeneratedTip:
    """A watchlist tip ready for Stage 1 approval."""
    symbol: str
    bias: str
    reason: str
    confidence: str
    quality_status: str
    quality_score: int
    composite_score: float
    modules_agreeing: int
    invalid_if: str
    next_event: str
    avoid: bool
    generated_at: str = field(default_factory=lambda: datetime.utcnow().isoformat() + "Z")

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class RiskEngine:
    """
    Aggregates module scores → applies filters → produces tip candidates.

    Usage:
        engine = RiskEngine(store)
        tips = engine.generate_tips(trade_date, scored_stocks)
    """

    def __init__(self, store=None, config: Optional[Dict] = None):
        self.store = store
        self.config = config or {}
        self.daily_cap = self.config.get("daily_tip_cap", DAILY_TIP_CAP)
        self.pause_threshold = self.config.get("expectancy_pause_threshold", EXPECTANCY_PAUSE_THRESHOLD)

    # ── Public API ────────────────────────────────────────────────────────

    def generate_tips(
        self,
        trade_date: date,
        scored_stocks: List[Dict[str, Any]],
        regime: Optional[Dict] = None,
    ) -> List[GeneratedTip]:
        """
        scored_stocks: list of dicts with keys:
            symbol, news_score, global_score, derivatives_score, technical_score,
            quality_status, quality_score, next_event, overnight_move_pct, atr_pct
        regime: optional dict from regime_filter()
        """
        if self._should_auto_pause(trade_date):
            logger.warning("Auto-pause: rolling 30-day expectancy below threshold")
            return []

        regime = regime or self._default_regime()
        tips: List[GeneratedTip] = []
        avoid: List[GeneratedTip] = []

        # Sort by composite score descending
        candidates = []
        for s in scored_stocks:
            candidate = self._evaluate_candidate(s, regime)
            if candidate is not None:
                candidates.append(candidate)

        candidates.sort(key=lambda c: c.composite_score, reverse=True)

        for cand in candidates:
            if cand.avoid:
                avoid.append(GeneratedTip(
                    symbol=cand.symbol,
                    bias="Bearish",
                    reason=cand.reason,
                    confidence=cand.confidence,
                    quality_status=cand.quality_status,
                    quality_score=cand.quality_score,
                    composite_score=cand.composite_score,
                    modules_agreeing=cand.modules_agreeing,
                    invalid_if=cand.invalid_if,
                    next_event=cand.next_event,
                    avoid=True,
                ))
            elif len(tips) < self.daily_cap:
                tips.append(GeneratedTip(
                    symbol=cand.symbol,
                    bias=cand.bias,
                    reason=cand.reason,
                    confidence=cand.confidence,
                    quality_status=cand.quality_status,
                    quality_score=cand.quality_score,
                    composite_score=cand.composite_score,
                    modules_agreeing=cand.modules_agreeing,
                    invalid_if=cand.invalid_if,
                    next_event=cand.next_event,
                    avoid=False,
                ))

        logger.info(
            "Generated %d tips, %d avoid entries for %s",
            len(tips), len(avoid), trade_date
        )
        return tips + avoid

    def regime_filter(self, fii_net: float, us_signal: float, gift_nifty_signal: float) -> Dict:
        """
        Returns regime dict. Publishes more tips when signals agree.
        """
        signals = [fii_net, us_signal, gift_nifty_signal]
        positive = sum(1 for s in signals if s > 0)
        negative = sum(1 for s in signals if s < 0)

        if positive >= 2:
            regime_bias = "BULLISH"
            tip_multiplier = 1.0
        elif negative >= 2:
            regime_bias = "BEARISH"
            tip_multiplier = 0.5   # reduce tips in bearish regime
        else:
            regime_bias = "NEUTRAL"
            tip_multiplier = 0.75

        return {
            "bias": regime_bias,
            "tip_multiplier": tip_multiplier,
            "fii_net": fii_net,
            "us_signal": us_signal,
            "gift_nifty_signal": gift_nifty_signal,
            "no_trade_today": negative == 3,
        }

    def compute_composite_score(self, module_scores: Dict[str, float]) -> float:
        """Weighted composite score from module scores (-1 to +1)."""
        score = 0.0
        total_weight = 0.0
        for module, weight in MODULE_WEIGHTS.items():
            if module in module_scores and module_scores[module] is not None:
                score += module_scores[module] * weight
                total_weight += weight
        if total_weight == 0:
            return 0.0
        # Normalise if some modules missing
        return score / total_weight if total_weight < 1.0 else score

    # ── Internal helpers ──────────────────────────────────────────────────

    def _evaluate_candidate(
        self, s: Dict[str, Any], regime: Dict
    ) -> Optional[TipCandidate]:
        symbol = s.get("symbol", "UNKNOWN")

        # Hard block: quality gate blocked
        if s.get("quality_status") == "Block":
            return None

        module_scores = {
            "news":        s.get("news_score", 0.0) or 0.0,
            "global":      s.get("global_score", 0.0) or 0.0,
            "derivatives": s.get("derivatives_score", 0.0) or 0.0,
            "technical":   s.get("technical_score", 0.0) or 0.0,
        }

        composite = self.compute_composite_score(module_scores)
        modules_agreeing = sum(1 for v in module_scores.values() if v > 0)

        # Agreement rule: at least 3 of 4 modules must agree
        if modules_agreeing < AGREEMENT_MIN:
            # Still add as "Avoid" if composite is sufficiently negative
            if composite < -0.2:
                return TipCandidate(
                    symbol=symbol, composite_score=composite,
                    module_scores=module_scores, modules_agreeing=modules_agreeing,
                    confidence="Watchlist only", quality_status=s.get("quality_status", "Pass"),
                    quality_score=s.get("quality_score", 50), bias="Bearish",
                    reason=self._reason(symbol, module_scores, composite),
                    invalid_if=self._invalid_if(symbol, module_scores),
                    next_event=s.get("next_event", "None scheduled"),
                    regime_ok=True, avoid=True,
                )
            return None

        # Don't-chase: skip stocks that moved > 3-4% overnight
        overnight_move = abs(s.get("overnight_move_pct", 0.0) or 0.0)
        if overnight_move > 3.5:
            logger.debug("Skipping %s: overnight move %.1f%%", symbol, overnight_move)
            return None

        # ATR check: skip if ATR too large vs typical stop-loss
        atr_pct = s.get("atr_pct", 1.0) or 1.0
        if atr_pct > 4.0:
            logger.debug("Skipping %s: ATR %.1f%% too large", symbol, atr_pct)
            return None

        # Regime adjustment
        regime_ok = not regime.get("no_trade_today", False)

        # Confidence
        if modules_agreeing >= HIGH_CONFIDENCE_MIN:
            confidence = "High confidence"
        elif modules_agreeing >= AGREEMENT_MIN:
            confidence = "Medium"
        else:
            confidence = "Watchlist only"

        # Bearish composite → Avoid today list
        if composite < 0:
            return TipCandidate(
                symbol=symbol, composite_score=composite,
                module_scores=module_scores, modules_agreeing=modules_agreeing,
                confidence=confidence, quality_status=s.get("quality_status", "Pass"),
                quality_score=s.get("quality_score", 50), bias="Bearish",
                reason=self._reason(symbol, module_scores, composite),
                invalid_if=self._invalid_if(symbol, module_scores),
                next_event=s.get("next_event", "None scheduled"),
                regime_ok=regime_ok, avoid=True,
            )

        return TipCandidate(
            symbol=symbol, composite_score=composite,
            module_scores=module_scores, modules_agreeing=modules_agreeing,
            confidence=confidence, quality_status=s.get("quality_status", "Pass"),
            quality_score=s.get("quality_score", 50), bias="Bullish",
            reason=self._reason(symbol, module_scores, composite),
            invalid_if=self._invalid_if(symbol, module_scores),
            next_event=s.get("next_event", "None scheduled"),
            regime_ok=regime_ok, avoid=False,
        )

    def _reason(self, symbol: str, scores: Dict[str, float], composite: float) -> str:
        top = sorted(scores.items(), key=lambda x: x[1], reverse=True)
        drivers = [f"{m} ({v:+.2f})" for m, v in top[:2] if v != 0]
        direction = "bullish" if composite > 0 else "bearish"
        return f"{symbol} is {direction}. Key drivers: {', '.join(drivers) or 'mixed signals'}."

    def _invalid_if(self, symbol: str, scores: Dict[str, float]) -> str:
        return (
            f"Idea invalid if: {symbol} gaps down >3% at open, "
            "Nifty breaks below prior-day low, or fresh negative news appears before 9:15 AM."
        )

    def _default_regime(self) -> Dict:
        return {"bias": "NEUTRAL", "tip_multiplier": 1.0, "no_trade_today": False}

    def _should_auto_pause(self, trade_date: date) -> bool:
        """Check rolling 30-day net expectancy; return True to pause."""
        if self.store is None:
            return False
        try:
            from datetime import timedelta
            start = trade_date - timedelta(days=EXPECTANCY_WINDOW_DAYS)
            total_pnl = 0.0
            count = 0
            d = start
            while d < trade_date:
                state = self.store.read_state(d)
                for tip in state.get("locked_tips", []):
                    outcome = tip.get("outcome_pnl")
                    if outcome is not None:
                        total_pnl += float(outcome)
                        count += 1
                d += timedelta(days=1)
            if count == 0:
                return False
            expectancy = total_pnl / count
            return expectancy < self.pause_threshold
        except Exception as e:
            logger.warning("Auto-pause check failed: %s", e)
            return False

"""
Live tip status state machine — Phase 6.

Locked levels (entry, SL, T1, T2) are NEVER modified here.
Only the status layer updates.

State transitions:
  Watchlist → Confirmed (level lock at ~9:10)
  Confirmed → Cancelled_PreOpen (adverse IEP) | Active (market open 9:15)
  Active → Triggered (entry crossed + volume confirmed, from 9:30)
         → Expired (11:00 AM not triggered)
         → Emergency_Cancelled (analyst kill)
  Triggered → Caution (news / adverse move warning)
            → Exit_Early_Advisory (analyst-approved exit)
            → Target1_Hit → SL moved to entry (SL_At_Entry sub-state)
            → Target2_Hit
            → SL_Hit
            → Squared_Off (3:15 PM forced)
            → Emergency_Cancelled
  Caution   → Exit_Early_Advisory | Triggered (caution cleared)
  *         → Emergency_Cancelled (analyst kill at any live state)
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, time
from enum import Enum
from typing import Any, Callable, Dict, List, Optional
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


class TipStatus(str, Enum):
    WATCHLIST           = "Watchlist"
    CONFIRMED           = "Confirmed"
    CANCELLED_PREOPEN   = "Cancelled_PreOpen"
    EMERGENCY_CANCELLED = "Emergency_Cancelled"
    ACTIVE              = "Active"
    TRIGGERED           = "Triggered"
    CAUTION             = "Caution"
    EXIT_EARLY_ADVISORY = "Exit_Early_Advisory"
    EXPIRED             = "Expired"
    TARGET1_HIT         = "Target1_Hit"
    TARGET2_HIT         = "Target2_Hit"
    SL_HIT              = "SL_Hit"
    SQUARED_OFF         = "Squared_Off"


# Terminal states — no further transitions allowed
TERMINAL_STATES = {
    TipStatus.CANCELLED_PREOPEN,
    TipStatus.EMERGENCY_CANCELLED,
    TipStatus.EXPIRED,
    TipStatus.TARGET2_HIT,
    TipStatus.SL_HIT,
    TipStatus.SQUARED_OFF,
}

# States that mean the tip is live and needs price monitoring
LIVE_STATES = {TipStatus.ACTIVE, TipStatus.TRIGGERED, TipStatus.CAUTION,
               TipStatus.EXIT_EARLY_ADVISORY, TipStatus.TARGET1_HIT}


@dataclass
class StatusTransition:
    symbol: str
    from_status: TipStatus
    to_status: TipStatus
    reason: str
    timestamp: str  # ISO-8601 IST
    analyst_id: Optional[str] = None
    price: Optional[float] = None
    extra: Dict[str, Any] = field(default_factory=dict)


@dataclass
class TipState:
    symbol: str
    status: TipStatus
    # locked levels — NEVER mutated after lock
    entry: float = 0.0
    sl: float = 0.0
    target1: float = 0.0
    target2: float = 0.0
    # running state
    sl_moved_to_entry: bool = False
    target1_hit_at: Optional[str] = None
    confirmed_at: Optional[str] = None
    triggered_at: Optional[str] = None
    transitions: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["status"] = self.status.value
        return d


class StatusEngine:
    """
    Manages live status for all tips in a trading day.

    Usage:
        engine = StatusEngine(store, notifier)
        engine.load_from_state(today_state_dict)
        engine.on_price_tick(symbol, price, volume, candle_time)
        engine.check_expirations(now)
        engine.force_square_off(now)   # called at 3:15 PM IST
    """

    ENTRY_WINDOW_START = time(9, 30)
    EXPIRY_TIME        = time(11, 0)
    SQUARE_OFF_TIME    = time(15, 15)

    def __init__(
        self,
        store=None,
        notifier=None,
        volume_avg_fn: Optional[Callable[[str, int], float]] = None,
        volume_threshold: float = 1.2,
    ):
        self._tips: Dict[str, TipState] = {}
        self._lock = threading.Lock()
        self._store = store          # FileStore — for audit logging
        self._notifier = notifier    # NotificationService
        # volume_avg_fn(symbol, minute_of_day) → avg volume for that minute
        self._volume_avg_fn = volume_avg_fn or (lambda s, m: 0.0)
        self._volume_threshold = volume_threshold
        self._on_transition_callbacks: List[Callable[[StatusTransition], None]] = []

    # ── Loading ──────────────────────────────────────────────────────────────

    def load_from_state(self, state: Dict[str, Any]):
        """Populate engine from today's JSON state dict (locked_tips section)."""
        locked = state.get("locked_tips", {})
        with self._lock:
            for symbol, tip_data in locked.items():
                raw_status = tip_data.get("status", TipStatus.ACTIVE.value)
                try:
                    status = TipStatus(raw_status)
                except ValueError:
                    status = TipStatus.ACTIVE
                ts = TipState(
                    symbol=symbol,
                    status=status,
                    entry=float(tip_data.get("entry", 0)),
                    sl=float(tip_data.get("sl", 0)),
                    target1=float(tip_data.get("target1", 0)),
                    target2=float(tip_data.get("target2", 0)),
                    sl_moved_to_entry=tip_data.get("sl_moved_to_entry", False),
                    target1_hit_at=tip_data.get("target1_hit_at"),
                    triggered_at=tip_data.get("triggered_at"),
                    transitions=tip_data.get("transitions", []),
                )
                self._tips[symbol] = ts

    def register_tip(self, symbol: str, entry: float, sl: float,
                     target1: float, target2: float):
        """Register a freshly locked tip as Active."""
        with self._lock:
            ts = TipState(
                symbol=symbol,
                status=TipStatus.ACTIVE,
                entry=entry, sl=sl, target1=target1, target2=target2,
            )
            self._tips[symbol] = ts
        self._transition(symbol, TipStatus.ACTIVE, "Levels locked — tip is now active", price=entry)

    # ── Price tick ───────────────────────────────────────────────────────────

    def on_price_tick(self, symbol: str, price: float, volume: float,
                      candle_time: datetime):
        """
        Main entry point called every minute for each live tip.
        candle_time must be timezone-aware (IST).
        """
        with self._lock:
            ts = self._tips.get(symbol)
            if ts is None or ts.status in TERMINAL_STATES:
                return
            if ts.status not in LIVE_STATES:
                return

        t = candle_time.astimezone(IST).time()

        # Entry trigger window: 9:30 – 11:00
        if ts.status == TipStatus.ACTIVE:
            if t >= self.ENTRY_WINDOW_START and t < self.EXPIRY_TIME:
                self._check_entry_trigger(ts, price, volume, candle_time)
            return

        if ts.status in {TipStatus.TRIGGERED, TipStatus.CAUTION,
                         TipStatus.EXIT_EARLY_ADVISORY, TipStatus.TARGET1_HIT}:
            self._check_sl_and_targets(ts, price, candle_time)

    def _check_entry_trigger(self, ts: TipState, price: float, volume: float,
                              candle_time: datetime):
        """Trigger when price crosses entry AND volume is above same-time-of-day avg."""
        if price < ts.entry:
            return
        minute_of_day = candle_time.astimezone(IST).hour * 60 + candle_time.astimezone(IST).minute
        avg_vol = self._volume_avg_fn(ts.symbol, minute_of_day)
        volume_ok = (avg_vol == 0) or (volume >= avg_vol * self._volume_threshold)
        if not volume_ok:
            return
        with self._lock:
            ts.triggered_at = candle_time.isoformat()
        self._transition(ts.symbol, TipStatus.TRIGGERED,
                         f"Entry triggered at ₹{price:.2f} with volume confirmation",
                         price=price)
        if self._notifier:
            self._notifier.send(ts.symbol, "triggered", price=price,
                                entry=ts.entry, sl=ts.sl, target1=ts.target1)

    def _check_sl_and_targets(self, ts: TipState, price: float,
                               candle_time: datetime):
        """Check SL / T1 / T2 for a triggered tip. Same-candle: SL wins."""
        sl_hit    = price <= ts.sl
        t1_hit    = (not ts.sl_moved_to_entry) and (price >= ts.target1)
        t2_hit    = price >= ts.target2
        effective_sl = ts.entry if ts.sl_moved_to_entry else ts.sl

        # SL first (conservative same-candle rule)
        if price <= effective_sl:
            self._transition(ts.symbol, TipStatus.SL_HIT,
                             f"Stop-loss hit at ₹{price:.2f}", price=price)
            if self._notifier:
                self._notifier.send(ts.symbol, "sl_hit", price=price, sl=effective_sl)
            return

        if t2_hit:
            self._transition(ts.symbol, TipStatus.TARGET2_HIT,
                             f"Target 2 hit at ₹{price:.2f}", price=price)
            if self._notifier:
                self._notifier.send(ts.symbol, "target_hit", price=price,
                                    target=ts.target2, which=2)
            return

        if t1_hit and not ts.sl_moved_to_entry:
            with self._lock:
                ts.sl_moved_to_entry = True
                ts.target1_hit_at = candle_time.isoformat()
            self._transition(ts.symbol, TipStatus.TARGET1_HIT,
                             f"Target 1 hit at ₹{price:.2f}; SL moved to entry ₹{ts.entry:.2f}",
                             price=price)
            if self._notifier:
                self._notifier.send(ts.symbol, "target_hit", price=price,
                                    target=ts.target1, which=1)

    # ── Expiry / Square-off ───────────────────────────────────────────────────

    def check_expirations(self, now: datetime):
        """Call at or after 11:00 AM IST to expire untriggered tips."""
        t = now.astimezone(IST).time()
        if t < self.EXPIRY_TIME:
            return
        with self._lock:
            symbols = list(self._tips.keys())
        for symbol in symbols:
            ts = self._tips[symbol]
            if ts.status == TipStatus.ACTIVE:
                self._transition(symbol, TipStatus.EXPIRED,
                                 "Not triggered by 11:00 AM — expired")
                if self._notifier:
                    self._notifier.send(symbol, "expired")

    def force_square_off(self, now: datetime):
        """Call at 3:15 PM IST. Square off all live triggered tips."""
        t = now.astimezone(IST).time()
        if t < self.SQUARE_OFF_TIME:
            return
        with self._lock:
            symbols = list(self._tips.keys())
        for symbol in symbols:
            ts = self._tips[symbol]
            if ts.status in {TipStatus.TRIGGERED, TipStatus.CAUTION,
                             TipStatus.EXIT_EARLY_ADVISORY, TipStatus.TARGET1_HIT}:
                self._transition(symbol, TipStatus.SQUARED_OFF,
                                 "Mandatory 3:15 PM square-off")
                if self._notifier:
                    self._notifier.send(symbol, "square_off")

    # ── Analyst actions ──────────────────────────────────────────────────────

    def mark_caution(self, symbol: str, reason: str, analyst_id: str = "system"):
        self._analyst_transition(symbol, TipStatus.CAUTION, reason, analyst_id,
                                 allowed_from={TipStatus.TRIGGERED})

    def issue_exit_advisory(self, symbol: str, reason: str, analyst_id: str):
        self._analyst_transition(symbol, TipStatus.EXIT_EARLY_ADVISORY, reason, analyst_id,
                                 allowed_from={TipStatus.TRIGGERED, TipStatus.CAUTION})
        if self._notifier:
            self._notifier.send(symbol, "exit_advisory", reason=reason)

    def emergency_cancel(self, symbol: str, reason: str, analyst_id: str):
        """Cancel a single tip at any live state."""
        ts = self._tips.get(symbol)
        if ts is None:
            raise ValueError(f"Unknown tip: {symbol}")
        if ts.status in TERMINAL_STATES:
            raise ValueError(f"{symbol} is already in terminal state {ts.status.value}")
        self._transition(symbol, TipStatus.EMERGENCY_CANCELLED, reason,
                         analyst_id=analyst_id)
        if self._notifier:
            self._notifier.send(symbol, "emergency_cancel", reason=reason)

    # ── Internal ─────────────────────────────────────────────────────────────

    def _analyst_transition(self, symbol: str, to_status: TipStatus,
                             reason: str, analyst_id: str,
                             allowed_from: set):
        ts = self._tips.get(symbol)
        if ts is None:
            raise ValueError(f"Unknown tip: {symbol}")
        if ts.status not in allowed_from:
            raise ValueError(
                f"Cannot move {symbol} to {to_status.value} from {ts.status.value}")
        self._transition(symbol, to_status, reason, analyst_id=analyst_id)

    def _transition(self, symbol: str, to_status: TipStatus, reason: str,
                    analyst_id: Optional[str] = None, price: Optional[float] = None,
                    extra: Optional[Dict] = None):
        now_ist = datetime.now(IST).isoformat()
        with self._lock:
            ts = self._tips.get(symbol)
            if ts is None:
                return
            from_status = ts.status
            ts.status = to_status
            tr_dict = {
                "from": from_status.value,
                "to": to_status.value,
                "reason": reason,
                "timestamp": now_ist,
                "analyst_id": analyst_id,
                "price": price,
            }
            ts.transitions.append(tr_dict)

        transition = StatusTransition(
            symbol=symbol,
            from_status=from_status,
            to_status=to_status,
            reason=reason,
            timestamp=now_ist,
            analyst_id=analyst_id,
            price=price,
            extra=extra or {},
        )

        # Audit log
        if self._store:
            self._store.append_audit({
                "event": "tip_status_change",
                "symbol": symbol,
                "from_status": from_status.value,
                "to_status": to_status.value,
                "reason": reason,
                "analyst_id": analyst_id,
                "price": price,
                "timestamp": now_ist,
            })

        for cb in self._on_transition_callbacks:
            try:
                cb(transition)
            except Exception:
                pass

    # ── Accessors ────────────────────────────────────────────────────────────

    def get_status(self, symbol: str) -> Optional[TipStatus]:
        ts = self._tips.get(symbol)
        return ts.status if ts else None

    def get_tip(self, symbol: str) -> Optional[TipState]:
        return self._tips.get(symbol)

    def all_tips(self) -> Dict[str, TipState]:
        return dict(self._tips)

    def snapshot(self) -> Dict[str, Any]:
        """Return serialisable snapshot for the state file."""
        return {sym: ts.to_dict() for sym, ts in self._tips.items()}

    def add_transition_callback(self, cb: Callable[[StatusTransition], None]):
        self._on_transition_callbacks.append(cb)

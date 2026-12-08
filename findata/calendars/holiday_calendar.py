"""
Holiday Calendar — Phase 1B.

Provides Indian market (NSE/BSE) and US market (NYSE/NASDAQ) holiday lists.
Logic:
  - Indian holidays: hardcoded for 2024–2026 from NSE official calendar.
    TODO: Fetch and cache the latest NSE holiday CSV annually.
  - US holidays: derived from pandas_market_calendars if available;
    otherwise hardcoded Federal holidays.

Key rules (from product spec):
  - Indian market holiday → NO publishing. Pipeline HALTS.
  - US market holiday → mark US module unavailable, redistribute weights,
    publish with fewer tips. Never halt the Indian pipeline for a US holiday.
"""
from __future__ import annotations

from datetime import date
from typing import Optional, Set


# ── NSE trading holidays 2024 ───────────────────────────────────────────────
NSE_HOLIDAYS_2024: Set[date] = {
    date(2024, 1, 22),   # Ram Lalla Pran Pratishtha
    date(2024, 1, 26),   # Republic Day
    date(2024, 3, 25),   # Holi
    date(2024, 3, 29),   # Good Friday
    date(2024, 4, 11),   # Id-Ul-Fitr (Ramadan Eid)
    date(2024, 4, 14),   # Dr. Baba Saheb Ambedkar Jayanti
    date(2024, 4, 17),   # Ram Navami
    date(2024, 4, 21),   # Mahavir Jayanti
    date(2024, 5, 23),   # Buddha Purnima
    date(2024, 6, 17),   # Bakri Id (Id-Ul-Adha)
    date(2024, 7, 17),   # Muharram
    date(2024, 8, 15),   # Independence Day
    date(2024, 10, 2),   # Mahatma Gandhi Jayanti
    date(2024, 10, 14),  # Dussehra
    date(2024, 11, 1),   # Diwali-Laxmi Puja
    date(2024, 11, 15),  # Gurunanak Jayanti
    date(2024, 12, 25),  # Christmas
}

# ── NSE trading holidays 2025 ───────────────────────────────────────────────
NSE_HOLIDAYS_2025: Set[date] = {
    date(2025, 2, 26),   # Mahashivratri
    date(2025, 3, 14),   # Holi
    date(2025, 3, 31),   # Id-Ul-Fitr (Ramadan Eid)
    date(2025, 4, 10),   # Shri Ram Navami
    date(2025, 4, 14),   # Dr. Baba Saheb Ambedkar Jayanti
    date(2025, 4, 18),   # Good Friday
    date(2025, 5, 1),    # Maharashtra Day
    date(2025, 8, 15),   # Independence Day
    date(2025, 8, 27),   # Ganesh Chaturthi
    date(2025, 10, 2),   # Mahatma Gandhi Jayanti
    date(2025, 10, 2),   # Dussehra (same date in 2025)
    date(2025, 10, 20),  # Diwali-Laxmi Puja (Muhurat trading session on this date instead of holiday — verify with NSE)
    date(2025, 10, 21),  # Diwali holiday (balipratipada)
    date(2025, 11, 5),   # Gurunanak Jayanti
    date(2025, 12, 25),  # Christmas
}

# ── NSE trading holidays 2026 ───────────────────────────────────────────────
# Source: NSE official circular (verify annually — NSE typically releases by November)
NSE_HOLIDAYS_2026: Set[date] = {
    date(2026, 1, 26),   # Republic Day
    date(2026, 3, 3),    # Mahashivratri (approx)
    date(2026, 3, 20),   # Holi (approx)
    date(2026, 4, 3),    # Good Friday (approx)
    date(2026, 4, 14),   # Dr. Baba Saheb Ambedkar Jayanti
    date(2026, 8, 15),   # Independence Day
    date(2026, 10, 2),   # Mahatma Gandhi Jayanti
    date(2026, 12, 25),  # Christmas
    # Add more as NSE releases official 2026 calendar
}

ALL_NSE_HOLIDAYS: Set[date] = NSE_HOLIDAYS_2024 | NSE_HOLIDAYS_2025 | NSE_HOLIDAYS_2026


# ── NYSE/NASDAQ Federal holidays ────────────────────────────────────────────
# Standard US market holidays (approximate; use pandas_market_calendars for exact dates)
US_MARKET_HOLIDAYS_2024: Set[date] = {
    date(2024, 1, 1),    # New Year's Day
    date(2024, 1, 15),   # Martin Luther King Jr. Day
    date(2024, 2, 19),   # Presidents' Day
    date(2024, 3, 29),   # Good Friday
    date(2024, 5, 27),   # Memorial Day
    date(2024, 6, 19),   # Juneteenth
    date(2024, 7, 4),    # Independence Day
    date(2024, 9, 2),    # Labor Day
    date(2024, 11, 28),  # Thanksgiving
    date(2024, 11, 29),  # Day after Thanksgiving (early close)
    date(2024, 12, 25),  # Christmas
}

US_MARKET_HOLIDAYS_2025: Set[date] = {
    date(2025, 1, 1),    # New Year's Day
    date(2025, 1, 20),   # Martin Luther King Jr. Day
    date(2025, 2, 17),   # Presidents' Day
    date(2025, 4, 18),   # Good Friday
    date(2025, 5, 26),   # Memorial Day
    date(2025, 6, 19),   # Juneteenth
    date(2025, 7, 4),    # Independence Day
    date(2025, 9, 1),    # Labor Day
    date(2025, 11, 27),  # Thanksgiving
    date(2025, 12, 25),  # Christmas
}

US_MARKET_HOLIDAYS_2026: Set[date] = {
    date(2026, 1, 1),    # New Year's Day
    date(2026, 1, 19),   # Martin Luther King Jr. Day (3rd Monday)
    date(2026, 2, 16),   # Presidents' Day (3rd Monday)
    date(2026, 4, 3),    # Good Friday (approx)
    date(2026, 5, 25),   # Memorial Day (last Monday)
    date(2026, 6, 19),   # Juneteenth
    date(2026, 7, 3),    # Independence Day (observed; July 4 is Saturday)
    date(2026, 9, 7),    # Labor Day (1st Monday)
    date(2026, 11, 26),  # Thanksgiving (4th Thursday)
    date(2026, 12, 25),  # Christmas
}

ALL_US_HOLIDAYS: Set[date] = (
    US_MARKET_HOLIDAYS_2024 | US_MARKET_HOLIDAYS_2025 | US_MARKET_HOLIDAYS_2026
)


class HolidayCalendar:
    """
    Utility to check whether a given date is a trading holiday.

    Try pandas_market_calendars first for authoritative data;
    fall back to hardcoded lists.
    """

    def __init__(self):
        self._pmc_available = self._check_pmc()

    def _check_pmc(self) -> bool:
        try:
            import pandas_market_calendars  # noqa: F401
            return True
        except ImportError:
            return False

    # ── Indian calendar ──────────────────────────────────────────────────────

    def is_indian_holiday(self, d: date) -> bool:
        """Return True if NSE is closed on this date."""
        if d.weekday() >= 5:   # Saturday=5, Sunday=6
            return True
        return d in ALL_NSE_HOLIDAYS

    def is_trading_day_india(self, d: date) -> bool:
        return not self.is_indian_holiday(d)

    def indian_holiday_name(self, d: date) -> Optional[str]:
        """Return holiday name or None if it's a trading day."""
        if d.weekday() == 5:
            return "Saturday"
        if d.weekday() == 6:
            return "Sunday"
        # Could extend with a name dict; left simple for now
        if d in ALL_NSE_HOLIDAYS:
            return "NSE Holiday"
        return None

    # ── US calendar ─────────────────────────────────────────────────────────

    def is_us_holiday(self, d: date) -> bool:
        """Return True if NYSE/NASDAQ is closed."""
        if d.weekday() >= 5:
            return True
        if self._pmc_available:
            try:
                import pandas_market_calendars as mcal
                nyse = mcal.get_calendar("NYSE")
                schedule = nyse.schedule(start_date=d.isoformat(), end_date=d.isoformat())
                return schedule.empty
            except Exception:
                pass
        return d in ALL_US_HOLIDAYS

    def is_trading_day_us(self, d: date) -> bool:
        return not self.is_us_holiday(d)

    # ── Combined ─────────────────────────────────────────────────────────────

    def day_status(self, d: date) -> dict:
        """Return dict with India and US trading-day status."""
        india = self.is_trading_day_india(d)
        us = self.is_trading_day_us(d)
        return {
            "date": d.isoformat(),
            "india_trading": india,
            "us_trading": us,
            "india_holiday_name": self.indian_holiday_name(d),
            "action": (
                "HALT_NO_PUBLISH" if not india else
                "PUBLISH_US_UNAVAILABLE" if not us else
                "NORMAL"
            ),
        }


# Module-level singleton
_calendar = HolidayCalendar()


def is_indian_holiday(d: date) -> bool:
    return _calendar.is_indian_holiday(d)


def is_us_holiday(d: date) -> bool:
    return _calendar.is_us_holiday(d)


def day_status(d: date) -> dict:
    return _calendar.day_status(d)

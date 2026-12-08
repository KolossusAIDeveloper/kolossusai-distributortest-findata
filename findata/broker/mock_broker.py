"""
MockBrokerAdapter — deterministic replay for offline testing.

Generates synthetic but consistent quotes seeded by (symbol, date).
Replays saved Parquet candles if available; otherwise generates synthetic data.
"""
from __future__ import annotations

import hashlib
import math
import os
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from .base_broker import BaseBrokerAdapter, PreOpenQuote, Quote

# Realistic-ish base prices for well-known symbols
BASE_PRICES = {
    "RELIANCE": 2900.0, "INFY": 1850.0, "TCS": 4200.0, "HDFCBANK": 1680.0,
    "ICICIBANK": 1280.0, "WIPRO": 575.0, "BHARTIARTL": 1650.0, "LT": 3750.0,
    "SUNPHARMA": 1950.0, "AXISBANK": 1180.0, "KOTAKBANK": 1850.0,
    "HINDUNILVR": 2550.0, "ITC": 465.0, "BAJFINANCE": 7200.0, "MARUTI": 11500.0,
    "NESTLEIND": 2350.0, "TITAN": 3650.0, "ULTRACEMCO": 11200.0,
    "POWERGRID": 335.0, "ONGC": 275.0,
}
DEFAULT_BASE = 500.0


def _seed_float(symbol: str, dt: date, offset: int = 0) -> float:
    key = f"{symbol}:{dt.isoformat()}:{offset}"
    h = int(hashlib.md5(key.encode()).hexdigest(), 16)
    return (h % 100000) / 100000.0  # 0–1


class MockBrokerAdapter(BaseBrokerAdapter):
    """
    Offline mock broker. All data is deterministic and synthetic.
    No network calls; no credentials required.
    """

    def __init__(self, data_dir: Optional[str] = None):
        self._data_dir = Path(data_dir) if data_dir else Path("data/broker_mock")
        self._data_dir.mkdir(parents=True, exist_ok=True)

    def name(self) -> str:
        return "MockBrokerAdapter"

    def get_quote(self, symbols: List[str]) -> Dict[str, Quote]:
        today = date.today()
        quotes: Dict[str, Quote] = {}
        for sym in symbols:
            base = BASE_PRICES.get(sym, DEFAULT_BASE)
            r = _seed_float(sym, today, offset=1)
            factor = 0.98 + r * 0.04      # ±2% around base
            ltp = round(base * factor, 2)
            prev_close = round(base * (0.985 + _seed_float(sym, today, offset=0) * 0.03), 2)
            high = round(ltp * (1 + _seed_float(sym, today, offset=2) * 0.015), 2)
            low = round(ltp * (1 - _seed_float(sym, today, offset=3) * 0.015), 2)
            volume = int(500_000 + _seed_float(sym, today, offset=4) * 2_000_000)
            quotes[sym] = Quote(
                symbol=sym,
                ltp=ltp,
                open=round(base * (0.99 + _seed_float(sym, today, offset=5) * 0.02), 2),
                high=high,
                low=low,
                close=prev_close,
                volume=volume,
                timestamp=datetime.now(timezone.utc).isoformat(),
                source="mock",
                stale=False,
            )
        return quotes

    def get_preopen_quotes(self, symbols: List[str]) -> Dict[str, PreOpenQuote]:
        today = date.today()
        quotes: Dict[str, PreOpenQuote] = {}
        for sym in symbols:
            base = BASE_PRICES.get(sym, DEFAULT_BASE)
            r = _seed_float(sym, today, offset=10)
            # IEP is typically very close to previous close ± 1–3%
            iep = round(base * (0.99 + r * 0.02), 2)
            iep_vol = int(50_000 + r * 150_000)
            buy_qty = int(iep_vol * (0.4 + _seed_float(sym, today, 11) * 0.3))
            sell_qty = int(iep_vol - buy_qty)
            quotes[sym] = PreOpenQuote(
                symbol=sym,
                iep=iep,
                iep_volume=iep_vol,
                total_buy_qty=buy_qty,
                total_sell_qty=sell_qty,
                timestamp=datetime.now(timezone.utc).isoformat(),
                source="mock",
                valid=True,
            )
        return quotes

    def get_intraday_candles(
        self,
        symbol: str,
        interval_minutes: int,
        from_dt: datetime,
        to_dt: datetime,
    ) -> Optional[pd.DataFrame]:
        """Generate synthetic 5-min OHLCV candles for the given range."""
        base = BASE_PRICES.get(symbol, DEFAULT_BASE)
        candles = []
        current = from_dt.replace(second=0, microsecond=0)
        price = base * (0.99 + _seed_float(symbol, from_dt.date(), 20) * 0.02)

        while current <= to_dt:
            r = _seed_float(symbol, current.date(), current.hour * 60 + current.minute)
            chg = (r - 0.5) * 0.004     # ±0.2% per candle
            o = round(price, 2)
            c = round(price * (1 + chg), 2)
            h = round(max(o, c) * (1 + _seed_float(symbol, current.date(), current.minute + 100) * 0.001), 2)
            l = round(min(o, c) * (1 - _seed_float(symbol, current.date(), current.minute + 200) * 0.001), 2)
            vol = int(10_000 + _seed_float(symbol, current.date(), current.minute + 300) * 50_000)
            candles.append({"datetime": current, "open": o, "high": h, "low": l, "close": c, "volume": vol})
            price = c
            current = current + pd.Timedelta(minutes=interval_minutes)

        if not candles:
            return None
        return pd.DataFrame(candles)

    def is_market_open(self) -> bool:
        now = datetime.now()
        # Market hours: 9:15 AM – 3:30 PM IST (UTC+5:30 = UTC+5h30m)
        h, m = now.hour, now.minute
        # Approximate: treat server local time
        return (9, 15) <= (h, m) <= (15, 30)

    def health_check(self) -> Dict:
        return {"adapter": self.name(), "status": "ok", "mode": "mock/offline"}

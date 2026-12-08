"""
Broker Adapter Interface — Phase 1B.

READ-ONLY. Provides live prices, intraday candles, and pre-open IEP quotes.
No order placement, funds, or portfolio calls are implemented or permitted.

Supported implementations:
  - MockBrokerAdapter: replays saved Parquet files for offline testing.
  - KiteAdapter (stub): structure for Zerodha Kite Connect (Phase 1B ready, not wired to live yet).
  - DhanAdapter (stub): structure for Dhan API.

The active adapter is chosen by BROKER_ADAPTER env var:
  mock | kite | dhan | upstox | angel   (default: mock)

NEVER commit API keys or access tokens.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime
from typing import Dict, List, Optional

import pandas as pd


@dataclass
class Quote:
    symbol: str
    ltp: float                   # Last traded price
    open: float
    high: float
    low: float
    close: float                 # Previous day close
    volume: int
    timestamp: str               # ISO format
    source: str = "broker"
    stale: bool = False


@dataclass
class PreOpenQuote:
    symbol: str
    iep: Optional[float]         # Indicative Equilibrium Price
    iep_volume: Optional[int]
    total_buy_qty: Optional[int]
    total_sell_qty: Optional[int]
    timestamp: str
    source: str = "broker"
    valid: bool = True           # False if IEP feed is missing / stale / implausible


class BaseBrokerAdapter(ABC):
    """
    Abstract broker adapter. All implementations must be READ-ONLY.

    SECURITY CONTRACT:
    - Never call order/modify/cancel endpoints.
    - Request read-only OAuth scopes only.
    - Log every API call in the audit trail.
    """

    @abstractmethod
    def name(self) -> str:
        """Return adapter name for logging."""

    @abstractmethod
    def get_quote(self, symbols: List[str]) -> Dict[str, Quote]:
        """
        Fetch live quotes for a list of NSE symbols.
        Returns dict of symbol → Quote. Missing symbols are absent from dict.
        """

    @abstractmethod
    def get_preopen_quotes(self, symbols: List[str]) -> Dict[str, PreOpenQuote]:
        """
        Fetch NSE pre-open session IEP quotes (~9:00–9:08 AM IST).
        Returns dict of symbol → PreOpenQuote.
        FAIL CLOSED: if IEP is missing/stale for a symbol, set valid=False.
        """

    @abstractmethod
    def get_intraday_candles(
        self,
        symbol: str,
        interval_minutes: int,
        from_dt: datetime,
        to_dt: datetime,
    ) -> Optional[pd.DataFrame]:
        """
        Fetch intraday OHLCV candles for a symbol.
        Returns DataFrame with columns: datetime, open, high, low, close, volume.
        Returns None on failure.
        """

    @abstractmethod
    def is_market_open(self) -> bool:
        """Return True if the exchange is currently in a trading session."""

    def health_check(self) -> Dict:
        """Optional connectivity check for circuit breaker."""
        return {"adapter": self.name(), "status": "unknown"}


def get_broker_adapter(data_dir: Optional[str] = None) -> BaseBrokerAdapter:
    """
    Factory — returns the configured broker adapter.
    Set BROKER_ADAPTER env var to: mock | kite | dhan | upstox | angel
    Default is 'mock' for safe offline operation.
    """
    adapter_name = os.environ.get("BROKER_ADAPTER", "mock").lower()

    if adapter_name == "mock":
        from .mock_broker import MockBrokerAdapter
        return MockBrokerAdapter(data_dir=data_dir)
    elif adapter_name == "kite":
        from .kite_broker import KiteBrokerAdapter
        return KiteBrokerAdapter()
    elif adapter_name == "dhan":
        from .dhan_broker import DhanBrokerAdapter
        return DhanBrokerAdapter()
    else:
        # Default to mock for any unknown value
        from .mock_broker import MockBrokerAdapter
        return MockBrokerAdapter(data_dir=data_dir)


import os  # noqa: E402  (needed for get_broker_adapter)

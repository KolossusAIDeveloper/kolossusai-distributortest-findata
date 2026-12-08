"""Base adapter interface. All adapters must implement this."""

from abc import ABC, abstractmethod
from datetime import date
from typing import Dict, Optional, Tuple

import pandas as pd


class BaseAdapter(ABC):
    """
    Swappable data adapter interface.
    Implementations: MockAdapter (offline replay), NSEAdapter, BrokerAdapter.
    """

    @abstractmethod
    def fetch_bhavcopy(self, trade_date: date) -> Tuple[Optional[pd.DataFrame], Dict]:
        """
        Fetch NSE equity bhavcopy (end-of-day OHLCV + delivery data).
        Returns (DataFrame | None, metadata dict with 'source', 'stale', 'error').
        """

    @abstractmethod
    def fetch_fo_bhavcopy(self, trade_date: date) -> Tuple[Optional[pd.DataFrame], Dict]:
        """Fetch NSE F&O bhavcopy."""

    @abstractmethod
    def fetch_fii_dii(self, trade_date: date) -> Tuple[Optional[pd.DataFrame], Dict]:
        """Fetch FII/DII cash market data."""

    @abstractmethod
    def fetch_participant_oi(self, trade_date: date) -> Tuple[Optional[pd.DataFrame], Dict]:
        """Fetch participant-wise OI data."""

    @abstractmethod
    def fetch_bulk_block(self, trade_date: date) -> Tuple[Optional[pd.DataFrame], Dict]:
        """Fetch bulk/block deal file."""

    @abstractmethod
    def fetch_corporate_actions(self, trade_date: date) -> Tuple[Optional[pd.DataFrame], Dict]:
        """Fetch corporate actions (splits, bonuses, dividends, rights)."""

    @abstractmethod
    def fetch_ban_list(self, trade_date: date) -> Tuple[Optional[pd.DataFrame], Dict]:
        """Fetch F&O ban list."""

    @abstractmethod
    def fetch_asm_gsm(self, trade_date: date) -> Tuple[Optional[pd.DataFrame], Dict]:
        """Fetch ASM/GSM lists."""

    def name(self) -> str:
        return self.__class__.__name__

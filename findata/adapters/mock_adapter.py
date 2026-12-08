"""
MockAdapter — replays deterministic synthetic data for offline testing.

Generates realistic NSE-like data without hitting any live feed.
Used for: CI tests, dev without credentials, backtesting scaffold.
"""

import random
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from .base import BaseAdapter

# 20 representative Nifty 100 symbols for the mock universe
MOCK_SYMBOLS = [
    "RELIANCE", "TCS", "HDFCBANK", "INFY", "ICICIBANK",
    "HINDUNILVR", "SBIN", "BHARTIARTL", "ITC", "KOTAKBANK",
    "LT", "AXISBANK", "ASIANPAINT", "MARUTI", "TITAN",
    "BAJFINANCE", "NESTLEIND", "WIPRO", "ULTRACEMCO", "SUNPHARMA",
]

SECTORS = {
    "RELIANCE": "Energy", "TCS": "IT", "HDFCBANK": "Banking", "INFY": "IT",
    "ICICIBANK": "Banking", "HINDUNILVR": "FMCG", "SBIN": "Banking",
    "BHARTIARTL": "Telecom", "ITC": "FMCG", "KOTAKBANK": "Banking",
    "LT": "Infra", "AXISBANK": "Banking", "ASIANPAINT": "Paints",
    "MARUTI": "Auto", "TITAN": "Consumer", "BAJFINANCE": "NBFC",
    "NESTLEIND": "FMCG", "WIPRO": "IT", "ULTRACEMCO": "Cement",
    "SUNPHARMA": "Pharma",
}

# Approximate price levels (not real-time)
BASE_PRICES = {
    "RELIANCE": 2800, "TCS": 4100, "HDFCBANK": 1750, "INFY": 1850,
    "ICICIBANK": 1300, "HINDUNILVR": 2600, "SBIN": 820, "BHARTIARTL": 1680,
    "ITC": 480, "KOTAKBANK": 1900, "LT": 3700, "AXISBANK": 1200,
    "ASIANPAINT": 2900, "MARUTI": 11000, "TITAN": 3600, "BAJFINANCE": 7200,
    "NESTLEIND": 2300, "WIPRO": 580, "ULTRACEMCO": 11800, "SUNPHARMA": 1950,
}


class MockAdapter(BaseAdapter):
    """
    Generates deterministic synthetic market data for a given trade date.
    Seed is derived from the date so the same date always gives the same data.
    """

    def __init__(self, seed_offset: int = 42):
        self.seed_offset = seed_offset

    def _rng(self, trade_date: date) -> np.random.Generator:
        seed = int(trade_date.strftime("%Y%m%d")) + self.seed_offset
        return np.random.default_rng(seed)

    def _ok(self, source: str = "mock") -> Dict:
        return {"source": source, "stale": False, "error": None}

    def fetch_bhavcopy(self, trade_date: date) -> Tuple[Optional[pd.DataFrame], Dict]:
        rng = self._rng(trade_date)
        rows = []
        for sym in MOCK_SYMBOLS:
            base = BASE_PRICES[sym]
            prev_close = base * (1 + rng.uniform(-0.015, 0.015))
            open_ = prev_close * (1 + rng.uniform(-0.008, 0.012))
            high = open_ * (1 + rng.uniform(0.002, 0.025))
            low = open_ * (1 - rng.uniform(0.002, 0.020))
            close = rng.uniform(low, high)
            volume = int(rng.integers(50_000, 2_000_000))
            trades = int(rng.integers(1000, 50000))
            turnover = close * volume
            delivery_pct = rng.uniform(20, 80)

            rows.append({
                "SYMBOL": sym,
                "SERIES": "EQ",
                "OPEN": round(open_, 2),
                "HIGH": round(high, 2),
                "LOW": round(low, 2),
                "CLOSE": round(close, 2),
                "PREV_CLOSE": round(prev_close, 2),
                "VOLUME": volume,
                "TRADES": trades,
                "TURNOVER": round(turnover, 0),
                "DELIVERY_QTY": int(volume * delivery_pct / 100),
                "DELIVERY_PCT": round(delivery_pct, 2),
                "SECTOR": SECTORS[sym],
                "TRADE_DATE": trade_date.isoformat(),
            })
        return pd.DataFrame(rows), self._ok()

    def fetch_fo_bhavcopy(self, trade_date: date) -> Tuple[Optional[pd.DataFrame], Dict]:
        rng = self._rng(trade_date)
        rows = []
        for sym in MOCK_SYMBOLS[:15]:
            base_oi = int(rng.integers(500_000, 10_000_000))
            prev_oi = int(base_oi * rng.uniform(0.85, 1.15))
            rows.append({
                "SYMBOL": sym,
                "EXPIRY_DT": (trade_date + timedelta(days=(25 - trade_date.day % 25))).isoformat(),
                "OPTION_TYPE": "XX",
                "STRIKE_PR": 0,
                "OPEN_INT": base_oi,
                "CHG_IN_OI": base_oi - prev_oi,
                "PREV_OI": prev_oi,
                "CLOSE": round(BASE_PRICES[sym] * rng.uniform(0.98, 1.02), 2),
                "PREV_CLOSE": round(BASE_PRICES[sym] * rng.uniform(0.97, 1.01), 2),
                "TRADE_DATE": trade_date.isoformat(),
            })
        return pd.DataFrame(rows), self._ok()

    def fetch_fii_dii(self, trade_date: date) -> Tuple[Optional[pd.DataFrame], Dict]:
        rng = self._rng(trade_date)
        fii_buy = round(rng.uniform(2000, 8000), 2)
        fii_sell = round(rng.uniform(1800, 7500), 2)
        dii_buy = round(rng.uniform(1500, 6000), 2)
        dii_sell = round(rng.uniform(1200, 5500), 2)
        df = pd.DataFrame([
            {
                "CATEGORY": "FII",
                "BUY_VALUE_CR": fii_buy,
                "SELL_VALUE_CR": fii_sell,
                "NET_VALUE_CR": round(fii_buy - fii_sell, 2),
                "TRADE_DATE": trade_date.isoformat(),
            },
            {
                "CATEGORY": "DII",
                "BUY_VALUE_CR": dii_buy,
                "SELL_VALUE_CR": dii_sell,
                "NET_VALUE_CR": round(dii_buy - dii_sell, 2),
                "TRADE_DATE": trade_date.isoformat(),
            },
        ])
        return df, self._ok()

    def fetch_participant_oi(self, trade_date: date) -> Tuple[Optional[pd.DataFrame], Dict]:
        rng = self._rng(trade_date)
        participants = ["FII", "DII", "CLIENT", "PRO"]
        rows = []
        for p in participants:
            long_oi = int(rng.integers(100_000, 5_000_000))
            short_oi = int(rng.integers(80_000, 4_500_000))
            rows.append({
                "PARTICIPANT": p,
                "LONG_OI": long_oi,
                "SHORT_OI": short_oi,
                "NET_OI": long_oi - short_oi,
                "TRADE_DATE": trade_date.isoformat(),
            })
        return pd.DataFrame(rows), self._ok()

    def fetch_bulk_block(self, trade_date: date) -> Tuple[Optional[pd.DataFrame], Dict]:
        rng = self._rng(trade_date)
        # Occasionally generate a block deal
        if rng.random() < 0.3:
            sym = MOCK_SYMBOLS[int(rng.integers(0, len(MOCK_SYMBOLS)))]
            df = pd.DataFrame([{
                "SYMBOL": sym,
                "CLIENT_NAME": "XYZ Mutual Fund",
                "DEAL_TYPE": "BLOCK",
                "QUANTITY": int(rng.integers(100_000, 2_000_000)),
                "PRICE": round(BASE_PRICES[sym] * rng.uniform(0.995, 1.005), 2),
                "TRADE_DATE": trade_date.isoformat(),
            }])
        else:
            df = pd.DataFrame(columns=["SYMBOL", "CLIENT_NAME", "DEAL_TYPE", "QUANTITY", "PRICE", "TRADE_DATE"])
        return df, self._ok()

    def fetch_corporate_actions(self, trade_date: date) -> Tuple[Optional[pd.DataFrame], Dict]:
        rng = self._rng(trade_date)
        # Rarely generate a split/bonus
        rows = []
        if rng.random() < 0.1:
            sym = MOCK_SYMBOLS[int(rng.integers(0, len(MOCK_SYMBOLS)))]
            action = rng.choice(["SPLIT", "BONUS"])
            rows.append({
                "SYMBOL": sym,
                "ACTION_TYPE": action,
                "EX_DATE": trade_date.isoformat(),
                "RATIO_FROM": 1,
                "RATIO_TO": 2 if action == "SPLIT" else 1,
                "RATIO_BONUS": 0 if action == "SPLIT" else 1,
                "RECORD_DATE": (trade_date + timedelta(days=2)).isoformat(),
            })
        return pd.DataFrame(rows) if rows else pd.DataFrame(
            columns=["SYMBOL", "ACTION_TYPE", "EX_DATE", "RATIO_FROM", "RATIO_TO", "RATIO_BONUS", "RECORD_DATE"]
        ), self._ok()

    def fetch_ban_list(self, trade_date: date) -> Tuple[Optional[pd.DataFrame], Dict]:
        rng = self._rng(trade_date)
        banned = [sym for sym in MOCK_SYMBOLS if rng.random() < 0.05]
        df = pd.DataFrame({"SYMBOL": banned, "TRADE_DATE": trade_date.isoformat()})
        return df, self._ok()

    def fetch_asm_gsm(self, trade_date: date) -> Tuple[Optional[pd.DataFrame], Dict]:
        rng = self._rng(trade_date)
        asm = [sym for sym in MOCK_SYMBOLS if rng.random() < 0.03]
        df = pd.DataFrame({
            "SYMBOL": asm,
            "LIST_TYPE": ["ASM"] * len(asm),
            "TRADE_DATE": trade_date.isoformat(),
        })
        return df, self._ok()

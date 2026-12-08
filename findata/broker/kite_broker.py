"""
KiteBrokerAdapter — Zerodha Kite Connect (Phase 1B stub).

READ-ONLY. Never implements order placement, funds, or portfolio calls.
Credentials via env vars: KITE_API_KEY, KITE_ACCESS_TOKEN.

This stub defines the full interface so the rest of the codebase can import it.
Wire up kiteconnect calls when you have live credentials and have confirmed
personal-use terms are satisfied.
"""
from __future__ import annotations

import os
from datetime import datetime
from typing import Dict, List, Optional

import pandas as pd

from .base_broker import BaseBrokerAdapter, PreOpenQuote, Quote


class KiteBrokerAdapter(BaseBrokerAdapter):
    """
    Zerodha Kite Connect adapter — READ-ONLY market data.

    Install: pip install kiteconnect
    Env vars required:
        KITE_API_KEY      — your Kite app API key
        KITE_ACCESS_TOKEN — today's access token (refreshed daily via login flow)

    Scopes requested: market data only. NEVER request order/portfolio scopes.
    """

    def __init__(self):
        self._api_key = os.environ.get("KITE_API_KEY", "")
        self._access_token = os.environ.get("KITE_ACCESS_TOKEN", "")
        self._kite = None   # Lazy init

    def _get_client(self):
        if self._kite is None:
            try:
                from kiteconnect import KiteConnect
                self._kite = KiteConnect(api_key=self._api_key)
                self._kite.set_access_token(self._access_token)
            except ImportError:
                raise RuntimeError("kiteconnect not installed: pip install kiteconnect")
        return self._kite

    def name(self) -> str:
        return "KiteBrokerAdapter"

    def get_quote(self, symbols: List[str]) -> Dict[str, Quote]:
        kite = self._get_client()
        instruments = [f"NSE:{s}" for s in symbols]
        raw = kite.quote(instruments)
        result = {}
        for sym in symbols:
            key = f"NSE:{sym}"
            if key not in raw:
                continue
            q = raw[key]
            result[sym] = Quote(
                symbol=sym,
                ltp=float(q["last_price"]),
                open=float(q["ohlc"]["open"]),
                high=float(q["ohlc"]["high"]),
                low=float(q["ohlc"]["low"]),
                close=float(q["ohlc"]["close"]),
                volume=int(q["volume"]),
                timestamp=datetime.utcnow().isoformat(),
                source="kite",
            )
        return result

    def get_preopen_quotes(self, symbols: List[str]) -> Dict[str, PreOpenQuote]:
        # Kite Connect does not expose a dedicated pre-open IEP endpoint.
        # Use the quote API during pre-open session; last_price ≈ IEP.
        quotes = self.get_quote(symbols)
        result = {}
        for sym, q in quotes.items():
            result[sym] = PreOpenQuote(
                symbol=sym,
                iep=q.ltp,
                iep_volume=q.volume,
                total_buy_qty=None,
                total_sell_qty=None,
                timestamp=q.timestamp,
                source="kite_preopen_proxy",
                valid=True,
            )
        return result

    def get_intraday_candles(
        self,
        symbol: str,
        interval_minutes: int,
        from_dt: datetime,
        to_dt: datetime,
    ) -> Optional[pd.DataFrame]:
        kite = self._get_client()
        interval_map = {1: "minute", 3: "3minute", 5: "5minute", 10: "10minute",
                        15: "15minute", 30: "30minute", 60: "60minute"}
        interval = interval_map.get(interval_minutes, "5minute")
        instrument_token = self._get_instrument_token(symbol)
        if not instrument_token:
            return None
        records = kite.historical_data(
            instrument_token=instrument_token,
            from_date=from_dt,
            to_date=to_dt,
            interval=interval,
        )
        if not records:
            return None
        df = pd.DataFrame(records)
        df = df.rename(columns={"date": "datetime"})
        return df[["datetime", "open", "high", "low", "close", "volume"]]

    def _get_instrument_token(self, symbol: str) -> Optional[int]:
        # In production, maintain a local instrument CSV cache.
        # This stub returns None; wire up after instrument CSV is downloaded.
        return None

    def is_market_open(self) -> bool:
        try:
            kite = self._get_client()
            # Kite does not have a direct is_market_open; use quote to infer
            return True  # Placeholder
        except Exception:
            return False

    def health_check(self) -> Dict:
        try:
            kite = self._get_client()
            profile = kite.profile()
            return {"adapter": self.name(), "status": "ok", "user": profile.get("user_id", "?")}
        except Exception as exc:
            return {"adapter": self.name(), "status": "error", "error": str(exc)}

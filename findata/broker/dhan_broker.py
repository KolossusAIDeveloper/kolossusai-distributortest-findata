"""
DhanBrokerAdapter — READ-ONLY adapter for the Dhan API.

Provides live quotes, pre-open IEP quotes, and intraday candles from Dhan.
No order placement, funds, or portfolio writes are implemented or permitted.

Credentials (never hard-code — always read from environment):
  DHAN_CLIENT_ID     : Your Dhan client ID
  DHAN_ACCESS_TOKEN  : Your Dhan access token (from https://dhanhq.co/developer)

Set BROKER_ADAPTER=dhan to activate.

Reference: https://dhanhq.co/docs/latest/
"""
from __future__ import annotations

import logging
import os
import time
from datetime import date, datetime, timezone
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from .base_broker import BaseBrokerAdapter, PreOpenQuote, Quote

logger = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")

# Dhan exchange segment codes
_EXCHANGE_NSE = "NSE_EQ"
_EXCHANGE_NSE_FO = "NSE_FNO"

# Dhan interval codes for intraday candles
_INTERVAL_MAP = {
    1: "1",
    5: "5",
    15: "15",
    25: "25",
    60: "60",
}

# Rate limit: Dhan allows ~10 req/s; we stay conservative
_REQUEST_DELAY_S = 0.15

# NSE symbol → Dhan security_id mapping for the most common Nifty 100 stocks.
# Dhan uses numeric security IDs. This is a curated map; unknown symbols are
# looked up via the instruments CSV at runtime (cached after first fetch).
_STATIC_SECURITY_IDS: Dict[str, str] = {
    "RELIANCE": "2885",
    "TCS": "11536",
    "INFY": "1594",
    "HDFCBANK": "1333",
    "ICICIBANK": "4963",
    "WIPRO": "3787",
    "BHARTIARTL": "10604",
    "LT": "11483",
    "SUNPHARMA": "3351",
    "AXISBANK": "5900",
    "KOTAKBANK": "1922",
    "HINDUNILVR": "1394",
    "ITC": "1660",
    "BAJFINANCE": "317",
    "MARUTI": "10999",
    "NESTLEIND": "17963",
    "TITAN": "3506",
    "ULTRACEMCO": "11532",
    "POWERGRID": "14977",
    "ONGC": "2475",
    "SBIN": "3045",
    "NTPC": "11630",
    "ADANIENT": "25",
    "ADANIPORTS": "15083",
    "COALINDIA": "12070",
    "DIVISLAB": "10243",
    "DRREDDY": "881",
    "EICHERMOT": "910",
    "GRASIM": "1232",
    "HCLTECH": "1348",
    "HEROMOTOCO": "1348",
    "HINDALCO": "1363",
    "JSWSTEEL": "11723",
    "M&M": "2031",
    "CIPLA": "694",
    "APOLLOHOSP": "157",
    "TATAMOTORS": "3456",
    "TATACONSUM": "3432",
    "TATASTEEL": "3499",
    "TECHM": "13538",
    "INDUSINDBK": "1620",
    "BPCL": "526",
    "BRITANNIA": "547",
    "BAJAJ-AUTO": "16669",
    "BAJAJFINSV": "16675",
    "ASIANPAINT": "236",
    "UPL": "11287",
    "SHREECEM": "3103",
}


class DhanBrokerAdapter(BaseBrokerAdapter):
    """
    Live READ-ONLY broker adapter for Dhan.

    Falls back gracefully on every error — returns Quote/PreOpenQuote with
    stale=True / valid=False rather than raising, so the pipeline can apply
    its own fail-closed logic.
    """

    _BASE_URL = "https://api.dhan.co"

    def __init__(self) -> None:
        self._client_id = os.environ.get("DHAN_CLIENT_ID", "")
        self._access_token = os.environ.get("DHAN_ACCESS_TOKEN", "")
        if not self._client_id or not self._access_token:
            logger.warning(
                "DhanBrokerAdapter: DHAN_CLIENT_ID or DHAN_ACCESS_TOKEN not set. "
                "All calls will return stale/invalid data. "
                "Set these env vars before using live mode."
            )
        self._session = requests.Session()
        self._session.headers.update({
            "access-token": self._access_token,
            "client-id": self._client_id,
            "Content-Type": "application/json",
            "Accept": "application/json",
        })
        # Instruments lookup cache: symbol → security_id
        self._security_id_cache: Dict[str, str] = dict(_STATIC_SECURITY_IDS)
        self._instruments_loaded = False

    # ------------------------------------------------------------------ #
    # Public interface                                                     #
    # ------------------------------------------------------------------ #

    def name(self) -> str:
        return "DhanBrokerAdapter"

    def get_quote(self, symbols: List[str]) -> Dict[str, Quote]:
        """Fetch live LTP quotes for a list of NSE symbols."""
        if not self._has_credentials():
            return self._stale_quotes(symbols)

        result: Dict[str, Quote] = {}
        securities = self._symbols_to_securities(symbols)
        if not securities:
            return result

        payload = {
            "NSE_EQ": [sid for sid in securities.values()]
        }

        try:
            resp = self._post("/v2/marketfeed/ltp", payload)
            data = resp.get("data", {}).get("NSE_EQ", {})
        except Exception as exc:
            logger.error("DhanBrokerAdapter.get_quote error: %s", exc)
            return self._stale_quotes(symbols)

        # Map security_id → symbol for reverse lookup
        sid_to_sym = {v: k for k, v in securities.items()}
        ts = datetime.now(timezone.utc).isoformat()

        for sid, item in data.items():
            sym = sid_to_sym.get(str(sid), str(sid))
            ltp = float(item.get("last_price", 0))
            result[sym] = Quote(
                symbol=sym,
                ltp=ltp,
                open=float(item.get("open_price", ltp)),
                high=float(item.get("high_price", ltp)),
                low=float(item.get("low_price", ltp)),
                close=float(item.get("close_price", ltp)),
                volume=int(item.get("volume", 0)),
                timestamp=ts,
                source="dhan",
                stale=False,
            )
        return result

    def get_preopen_quotes(self, symbols: List[str]) -> Dict[str, PreOpenQuote]:
        """
        Fetch NSE pre-open session IEP quotes (~9:00–9:08 AM IST).
        FAIL CLOSED: missing / invalid IEP → valid=False.
        """
        if not self._has_credentials():
            return self._invalid_preopen(symbols)

        securities = self._symbols_to_securities(symbols)
        if not securities:
            return self._invalid_preopen(symbols)

        payload = {
            "NSE_EQ": list(securities.values())
        }

        try:
            resp = self._post("/v2/marketfeed/quote", payload)
            data = resp.get("data", {}).get("NSE_EQ", {})
        except Exception as exc:
            logger.error("DhanBrokerAdapter.get_preopen_quotes error: %s", exc)
            # nse-bse-api fallback for pre-open quotes
            return self._preopen_via_nse_bse_api(symbols)

        sid_to_sym = {v: k for k, v in securities.items()}
        ts = datetime.now(timezone.utc).isoformat()
        result: Dict[str, PreOpenQuote] = {}

        for sid, item in data.items():
            sym = sid_to_sym.get(str(sid), str(sid))
            # Dhan returns last_price as the best available price;
            # pre-open IEP is exposed as open_price during the pre-open window
            iep_raw = item.get("open_price") or item.get("last_price")
            try:
                iep = float(iep_raw) if iep_raw else None
            except (TypeError, ValueError):
                iep = None

            valid = iep is not None and iep > 0
            result[sym] = PreOpenQuote(
                symbol=sym,
                iep=iep,
                iep_volume=int(item.get("volume", 0)),
                total_buy_qty=int(item.get("buy_quantity", 0)),
                total_sell_qty=int(item.get("sell_quantity", 0)),
                timestamp=ts,
                source="dhan",
                valid=valid,
            )

        # For any symbol that Dhan returned invalid/zero IEP, try nse-bse-api
        invalid_syms = [s for s, q in result.items() if not q.valid]
        if invalid_syms:
            fallback = self._preopen_via_nse_bse_api(invalid_syms)
            for sym, pq in fallback.items():
                if pq.valid:
                    result[sym] = pq

        return result

    def _preopen_via_nse_bse_api(self, symbols: List[str]) -> Dict[str, "PreOpenQuote"]:
        """
        Fallback: fetch pre-open IEP from nse-bse-api service.
        Returns PreOpenQuote with valid=False if service unavailable.
        """
        try:
            from findata.feeds.nse_bse_api import get_adapter as _nba
            _adapter = _nba()
            if not _adapter.is_available():
                logger.warning("DhanBrokerAdapter: nse-bse-api service not available for preopen fallback")
                return self._invalid_preopen(symbols)

            ts = datetime.now(timezone.utc).isoformat()
            result: Dict[str, PreOpenQuote] = {}

            for sym in symbols:
                try:
                    nbr = _adapter.get_preopen(sym)
                    if not nbr["ok"] or not nbr["data"]:
                        result[sym] = self._make_invalid_preopen(sym)
                        continue
                    raw = nbr["data"]
                    # nse-bse-api preOpen response has 'data' list with IEP per security
                    items = raw.get("data", []) if isinstance(raw, dict) else []
                    matched = next(
                        (i for i in items if str(i.get("metadata", {}).get("symbol", "")) == sym),
                        None,
                    )
                    if matched:
                        iep = matched.get("IEP") or matched.get("iep")
                        try:
                            iep = float(iep) if iep else None
                        except (TypeError, ValueError):
                            iep = None
                        result[sym] = PreOpenQuote(
                            symbol=sym,
                            iep=iep,
                            iep_volume=int(matched.get("totalTradedVolume", 0)),
                            total_buy_qty=0,
                            total_sell_qty=0,
                            timestamp=ts,
                            source="nse_bse_api",
                            valid=iep is not None and iep > 0,
                        )
                    else:
                        result[sym] = self._make_invalid_preopen(sym)
                except Exception as e:
                    logger.warning("nse-bse-api preopen fallback error for %s: %s", sym, e)
                    result[sym] = self._make_invalid_preopen(sym)

            return result
        except Exception as e:
            logger.warning("nse-bse-api preopen fallback init error: %s", e)
            return self._invalid_preopen(symbols)

    def get_intraday_candles(
        self,
        symbol: str,
        interval_minutes: int,
        from_dt: datetime,
        to_dt: datetime,
    ) -> Optional[pd.DataFrame]:
        """
        Fetch intraday OHLCV candles from Dhan.
        Returns DataFrame[datetime, open, high, low, close, volume] or None.
        """
        if not self._has_credentials():
            return None

        security_id = self._get_security_id(symbol)
        if not security_id:
            logger.warning("DhanBrokerAdapter: no security_id for symbol %s", symbol)
            return None

        interval_str = _INTERVAL_MAP.get(interval_minutes)
        if not interval_str:
            logger.warning(
                "DhanBrokerAdapter: unsupported interval %d min; "
                "valid: %s", interval_minutes, list(_INTERVAL_MAP.keys())
            )
            return None

        from_str = from_dt.astimezone(IST).strftime("%Y-%m-%d %H:%M:%S")
        to_str = to_dt.astimezone(IST).strftime("%Y-%m-%d %H:%M:%S")

        payload = {
            "securityId": security_id,
            "exchangeSegment": _EXCHANGE_NSE,
            "instrument": "EQUITY",
            "interval": interval_str,
            "oi": False,
            "fromDate": from_str,
            "toDate": to_str,
        }

        try:
            resp = self._post("/v2/charts/intraday", payload)
        except Exception as exc:
            logger.error("DhanBrokerAdapter.get_intraday_candles error: %s", exc)
            return None

        return self._parse_ohlcv(resp)

    def get_historical_candles(
        self,
        symbol: str,
        interval_minutes: int,
        from_date: date,
        to_date: date,
    ) -> Optional[pd.DataFrame]:
        """
        Fetch historical daily/intraday OHLCV from Dhan.
        For daily bars use interval_minutes=1440.
        """
        if not self._has_credentials():
            return None

        security_id = self._get_security_id(symbol)
        if not security_id:
            return None

        # Dhan historical endpoint uses date strings YYYY-MM-DD
        payload = {
            "securityId": security_id,
            "exchangeSegment": _EXCHANGE_NSE,
            "instrument": "EQUITY",
            "expiryCode": 0,
            "fromDate": from_date.strftime("%Y-%m-%d"),
            "toDate": to_date.strftime("%Y-%m-%d"),
        }

        try:
            resp = self._post("/v2/charts/historical", payload)
        except Exception as exc:
            logger.error("DhanBrokerAdapter.get_historical_candles error: %s", exc)
            return None

        return self._parse_ohlcv(resp)

    def is_market_open(self) -> bool:
        now_ist = datetime.now(IST)
        h, m = now_ist.hour, now_ist.minute
        return (9, 15) <= (h, m) <= (15, 30) and now_ist.weekday() < 5

    def health_check(self) -> Dict:
        if not self._has_credentials():
            return {
                "adapter": self.name(),
                "status": "no_credentials",
                "note": "Set DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN",
            }
        try:
            quotes = self.get_quote(["RELIANCE"])
            ok = "RELIANCE" in quotes and not quotes["RELIANCE"].stale
            return {
                "adapter": self.name(),
                "status": "ok" if ok else "degraded",
                "reliance_ltp": quotes.get("RELIANCE", {}).ltp if ok else None,
            }
        except Exception as exc:
            return {"adapter": self.name(), "status": "error", "error": str(exc)}

    # ------------------------------------------------------------------ #
    # Private helpers                                                      #
    # ------------------------------------------------------------------ #

    def _has_credentials(self) -> bool:
        return bool(self._client_id and self._access_token)

    def _post(self, path: str, payload: dict) -> dict:
        time.sleep(_REQUEST_DELAY_S)
        url = self._BASE_URL + path
        resp = self._session.post(url, json=payload, timeout=10)
        resp.raise_for_status()
        return resp.json()

    def _get_security_id(self, symbol: str) -> Optional[str]:
        if symbol in self._security_id_cache:
            return self._security_id_cache[symbol]
        # Try loading instruments list (once per session)
        if not self._instruments_loaded:
            self._load_instruments_list()
        return self._security_id_cache.get(symbol)

    def _load_instruments_list(self) -> None:
        """Download and cache the Dhan instruments list (CSV)."""
        self._instruments_loaded = True  # Mark before fetch to avoid re-entry
        try:
            url = "https://images.dhan.co/api-data/api-scrip-master.csv"
            resp = requests.get(url, timeout=20)
            resp.raise_for_status()
            from io import StringIO
            df = pd.read_csv(StringIO(resp.text), low_memory=False)
            # Columns: SEM_EXM_EXCH_ID, SEM_TRADING_SYMBOL, SEM_SMST_SECURITY_ID, ...
            nse_eq = df[df["SEM_EXM_EXCH_ID"].astype(str).str.strip() == "NSE"]
            for _, row in nse_eq.iterrows():
                sym = str(row.get("SEM_TRADING_SYMBOL", "")).strip()
                sid = str(row.get("SEM_SMST_SECURITY_ID", "")).strip()
                if sym and sid:
                    self._security_id_cache[sym] = sid
            logger.info(
                "DhanBrokerAdapter: loaded %d NSE symbols from instruments list",
                len(self._security_id_cache),
            )
        except Exception as exc:
            logger.warning("DhanBrokerAdapter: could not load instruments list: %s", exc)

    def _symbols_to_securities(self, symbols: List[str]) -> Dict[str, str]:
        """Return {symbol: security_id} for symbols we can resolve."""
        result = {}
        for sym in symbols:
            sid = self._get_security_id(sym)
            if sid:
                result[sym] = sid
            else:
                logger.warning("DhanBrokerAdapter: unknown symbol %s, skipping", sym)
        return result

    def _parse_ohlcv(self, resp: dict) -> Optional[pd.DataFrame]:
        """Parse Dhan candle API response into a standard DataFrame."""
        # Dhan returns parallel arrays: open, high, low, close, volume, start_Time
        try:
            opens = resp.get("open", [])
            highs = resp.get("high", [])
            lows = resp.get("low", [])
            closes = resp.get("close", [])
            volumes = resp.get("volume", [])
            timestamps = resp.get("start_Time", resp.get("timestamp", []))

            if not opens:
                return None

            dts = [
                datetime.fromtimestamp(int(ts), tz=IST) if isinstance(ts, (int, float))
                else pd.to_datetime(ts, utc=True).tz_convert(IST)
                for ts in timestamps
            ]

            df = pd.DataFrame({
                "datetime": dts,
                "open": [float(x) for x in opens],
                "high": [float(x) for x in highs],
                "low": [float(x) for x in lows],
                "close": [float(x) for x in closes],
                "volume": [int(x) for x in volumes],
            })
            df.sort_values("datetime", inplace=True)
            df.reset_index(drop=True, inplace=True)
            return df
        except Exception as exc:
            logger.error("DhanBrokerAdapter._parse_ohlcv: %s", exc)
            return None

    def _stale_quotes(self, symbols: List[str]) -> Dict[str, Quote]:
        ts = datetime.now(timezone.utc).isoformat()
        return {
            sym: Quote(
                symbol=sym, ltp=0.0, open=0.0, high=0.0, low=0.0, close=0.0,
                volume=0, timestamp=ts, source="dhan", stale=True,
            )
            for sym in symbols
        }

    def _invalid_preopen(self, symbols: List[str]) -> Dict[str, PreOpenQuote]:
        ts = datetime.now(timezone.utc).isoformat()
        return {sym: self._make_invalid_preopen(sym) for sym in symbols}

    def _make_invalid_preopen(self, symbol: str) -> "PreOpenQuote":
        return PreOpenQuote(
            symbol=symbol, iep=None, iep_volume=None,
            total_buy_qty=None, total_sell_qty=None,
            timestamp=datetime.now(timezone.utc).isoformat(),
            source="dhan", valid=False,
        )

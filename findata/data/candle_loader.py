"""
CandleLoader — fetches and caches 5-minute intraday OHLCV candles.

Data source: Yahoo Finance (yfinance) for prototyping.
Adapter interface is swappable — replace YFinanceCandleAdapter with a
broker adapter (Kite, Dhan, Upstox) for live use without changing the
loader contract.

Storage layout (append-only, never silently overwritten):
  data/candles/<SYMBOL>/date=YYYY-MM-DD/5min.parquet
  data/candles/<SYMBOL>/date=YYYY-MM-DD/5min_adj.parquet  ← split/bonus adjusted

Columns in both files:
  datetime (UTC ISO string), open, high, low, close, volume, symbol, trade_date

Adjustment: split/bonus from the NSE corporate actions file (same logic as
findata.adjust.price_adjust).  Dividend adjustments are NOT applied (they
distort pivots and ATR — use raw OHLC only).
"""

import logging
import time
from abc import ABC, abstractmethod
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

logger = logging.getLogger(__name__)

# ─── Adapter interface ────────────────────────────────────────────────────────

class BaseCandleAdapter(ABC):
    """Swappable source for intraday candles."""

    @abstractmethod
    def fetch(
        self, symbol: str, trade_date: date, interval: str = "5m"
    ) -> Tuple[Optional[pd.DataFrame], Dict]:
        """
        Return (df, meta) where df has columns:
          datetime (tz-aware), open, high, low, close, volume
        meta: {"source", "stale": bool, "error": str|None}
        """
        ...


class YFinanceCandleAdapter(BaseCandleAdapter):
    """
    Fetches 5-min candles from Yahoo Finance via yfinance.

    Limitations:
    - Yahoo tickers use '.NS' suffix for NSE stocks.
    - Free tier provides ~60 days of 5-min history.
    - Rate-limit: add backoff between calls.
    - Terms: for personal/internal prototyping only. Replace with a licensed
      broker feed before any redistribution or public use.
    - auto_adjust=False: never use Yahoo's dividend-adjusted prices (distorts
      pivots and ATR). Split/bonus adjustments come from NSE corporate actions.
    """

    NSE_OPEN_HOUR_UTC = 3   # 9:15 IST = 03:45 UTC
    NSE_OPEN_MIN_UTC = 45
    NSE_CLOSE_HOUR_UTC = 10  # 15:30 IST = 10:00 UTC
    NSE_CLOSE_MIN_UTC = 0

    def __init__(self, retry_delay: float = 2.0, max_retries: int = 3):
        self.retry_delay = retry_delay
        self.max_retries = max_retries

    def fetch(
        self, symbol: str, trade_date: date, interval: str = "5m"
    ) -> Tuple[Optional[pd.DataFrame], Dict]:
        try:
            import yfinance as yf
        except ImportError:
            return None, {"source": "yfinance", "stale": True, "error": "yfinance not installed"}

        ticker = f"{symbol}.NS"
        start = trade_date
        end = trade_date + timedelta(days=1)

        for attempt in range(self.max_retries):
            try:
                raw = yf.download(
                    ticker,
                    start=start.isoformat(),
                    end=end.isoformat(),
                    interval=interval,
                    progress=False,
                    auto_adjust=False,
                )
                if raw is None or raw.empty:
                    return None, {"source": "yfinance", "stale": False, "error": "empty response from Yahoo Finance — market may have been closed or symbol not found"}

                df = self._normalise_columns(raw, symbol)
                df = self._filter_nse_session(df, trade_date)

                if df.empty:
                    return None, {"source": "yfinance", "stale": False, "error": f"no NSE session bars after filtering for {trade_date}"}

                df["symbol"] = symbol
                df["trade_date"] = trade_date.isoformat()

                return df[["datetime", "open", "high", "low", "close", "volume", "symbol", "trade_date"]], \
                       {"source": "yfinance", "stale": False, "error": None}

            except Exception as e:
                logger.warning(f"yfinance attempt {attempt+1} failed for {ticker}: {e}")
                if attempt < self.max_retries - 1:
                    time.sleep(self.retry_delay * (2 ** attempt))

        return None, {"source": "yfinance", "stale": True, "error": "max retries exceeded"}

    def fetch_range(
        self, symbol: str, start: date, end: date, interval: str = "5m"
    ) -> Tuple[Optional[pd.DataFrame], Dict]:
        """
        Fetch multiple trading days in one API call (more efficient than
        per-day calls). Returns a combined DataFrame with all NSE session bars.
        yfinance free tier: max ~60 days of 5-min history.
        """
        try:
            import yfinance as yf
        except ImportError:
            return None, {"source": "yfinance", "stale": True, "error": "yfinance not installed"}

        ticker = f"{symbol}.NS"
        fetch_end = end + timedelta(days=1)

        for attempt in range(self.max_retries):
            try:
                raw = yf.download(
                    ticker,
                    start=start.isoformat(),
                    end=fetch_end.isoformat(),
                    interval=interval,
                    progress=False,
                    auto_adjust=False,
                )
                if raw is None or raw.empty:
                    return None, {"source": "yfinance", "stale": False, "error": "empty response"}

                df = self._normalise_columns(raw, symbol)

                # Add trade_date per row from the datetime
                df["trade_date"] = pd.to_datetime(df["datetime"]).dt.tz_localize(None).dt.normalize().dt.date.astype(str)
                # Shift IST date: UTC bars before 03:45 belong to previous calendar day — fix by using IST
                try:
                    dt_ist = pd.to_datetime(df["datetime"]).dt.tz_convert("Asia/Kolkata")
                    df["trade_date"] = dt_ist.dt.normalize().dt.strftime("%Y-%m-%d")
                except Exception:
                    pass

                df["symbol"] = symbol

                # Keep only bars within NSE session window
                df = df[df.apply(self._is_nse_bar, axis=1)]

                return df[["datetime", "open", "high", "low", "close", "volume", "symbol", "trade_date"]], \
                       {"source": "yfinance", "stale": False, "error": None}

            except Exception as e:
                logger.warning(f"yfinance range attempt {attempt+1} failed for {ticker}: {e}")
                if attempt < self.max_retries - 1:
                    time.sleep(self.retry_delay * (2 ** attempt))

        return None, {"source": "yfinance", "stale": True, "error": "max retries exceeded"}

    # ── helpers ────────────────────────────────────────────────────────────────

    @staticmethod
    def _normalise_columns(raw: pd.DataFrame, symbol: str) -> pd.DataFrame:
        """Flatten MultiIndex columns (yfinance v0.2+) and lowercase names."""
        if isinstance(raw.columns, pd.MultiIndex):
            # MultiIndex: (Price, Ticker) — take Price level only
            raw.columns = [c[0].lower().replace(" ", "_") for c in raw.columns]
        else:
            raw.columns = [c.lower().replace(" ", "_") for c in raw.columns]

        # yfinance sometimes returns 'adj_close'; drop it (we never use dividend adjustment)
        raw = raw.drop(columns=[c for c in raw.columns if "adj" in c], errors="ignore")

        raw.index.name = "datetime"
        raw = raw.reset_index()
        raw["datetime"] = raw["datetime"].astype(str)
        return raw

    @staticmethod
    def _filter_nse_session(df: pd.DataFrame, trade_date: date) -> pd.DataFrame:
        """Keep only bars from the NSE regular session (9:15–15:30 IST)."""
        try:
            dt = pd.to_datetime(df["datetime"])
            # Convert to IST if tz-aware
            if dt.dt.tz is not None:
                dt_ist = dt.dt.tz_convert("Asia/Kolkata")
            else:
                # Assume UTC, convert to IST
                dt_ist = dt.dt.tz_localize("UTC").dt.tz_convert("Asia/Kolkata")

            session_start = datetime(trade_date.year, trade_date.month, trade_date.day, 9, 15,
                                     tzinfo=dt_ist.iloc[0].tzinfo if len(dt_ist) > 0 else None)
            session_end = datetime(trade_date.year, trade_date.month, trade_date.day, 15, 30,
                                   tzinfo=dt_ist.iloc[0].tzinfo if len(dt_ist) > 0 else None)

            mask = (dt_ist >= session_start) & (dt_ist <= session_end)
            df = df[mask].copy()
            # Normalise datetime string to IST
            df["datetime"] = dt_ist[mask].dt.strftime("%Y-%m-%dT%H:%M:%S+05:30")
        except Exception as e:
            logger.warning(f"NSE session filter failed: {e} — returning unfiltered bars")
        return df.reset_index(drop=True)

    @staticmethod
    def _is_nse_bar(row) -> bool:
        """Row-level NSE session filter for range fetch."""
        try:
            dt = pd.to_datetime(row["datetime"])
            if dt.tzinfo is not None:
                dt_ist = dt.tz_convert("Asia/Kolkata")
            else:
                dt_ist = dt.tz_localize("UTC").tz_convert("Asia/Kolkata")
            h, m = dt_ist.hour, dt_ist.minute
            return (h, m) >= (9, 15) and (h, m) <= (15, 30)
        except Exception:
            return True


class MockCandleAdapter(BaseCandleAdapter):
    """
    Generates deterministic synthetic 5-min candles for offline testing.
    Does NOT call any external service.
    """

    def __init__(self, seed_offset: int = 42):
        self.seed_offset = seed_offset

    def fetch(
        self, symbol: str, trade_date: date, interval: str = "5m"
    ) -> Tuple[Optional[pd.DataFrame], Dict]:
        import numpy as np

        base_prices = {
            "RELIANCE": 2800, "TCS": 4100, "HDFCBANK": 1750, "INFY": 1850,
            "ICICIBANK": 1300, "SBIN": 820, "BHARTIARTL": 1680, "ITC": 480,
        }
        base = base_prices.get(symbol, 1000)
        seed = int(trade_date.strftime("%Y%m%d")) + self.seed_offset + hash(symbol) % 1000
        rng = np.random.default_rng(abs(seed))

        # NSE session: 9:15 to 15:30, 5-min bars = 75 bars
        rows = []
        open_price = base * (1 + rng.uniform(-0.01, 0.01))
        price = open_price
        # IST 9:15 = UTC 3:45
        bar_time = datetime(trade_date.year, trade_date.month, trade_date.day, 3, 45)

        for i in range(75):
            o = price
            move = rng.uniform(-0.003, 0.003)
            c = o * (1 + move)
            h = max(o, c) * (1 + rng.uniform(0.0, 0.002))
            l = min(o, c) * (1 - rng.uniform(0.0, 0.002))
            vol = int(rng.integers(10_000, 300_000))
            rows.append({
                "datetime": bar_time.isoformat(),
                "open": round(o, 2),
                "high": round(h, 2),
                "low": round(l, 2),
                "close": round(c, 2),
                "volume": vol,
                "symbol": symbol,
                "trade_date": trade_date.isoformat(),
            })
            price = c
            bar_time += timedelta(minutes=5)

        return pd.DataFrame(rows), {"source": "mock", "stale": False, "error": None}


# ─── CandleLoader ─────────────────────────────────────────────────────────────

class CandleLoader:
    """
    Fetches, adjusts, and stores 5-min candles.

    Usage:
        loader = CandleLoader(adapter=MockCandleAdapter(), base_dir="data/candles")
        raw, adj = loader.load(symbol="RELIANCE", trade_date=date(2026,10,1))
    """

    def __init__(
        self,
        adapter: Optional[BaseCandleAdapter] = None,
        base_dir: str = "data/candles",
        corporate_actions_df: Optional[pd.DataFrame] = None,
    ):
        self.adapter = adapter or MockCandleAdapter()
        self.base_dir = Path(base_dir)
        self.corp_actions = corporate_actions_df  # for split/bonus adjustment

    def _raw_path(self, symbol: str, trade_date: date) -> Path:
        p = self.base_dir / symbol / f"date={trade_date.isoformat()}" / "5min.parquet"
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def _adj_path(self, symbol: str, trade_date: date) -> Path:
        p = self.base_dir / symbol / f"date={trade_date.isoformat()}" / "5min_adj.parquet"
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def load(
        self,
        symbol: str,
        trade_date: date,
        force_fetch: bool = False,
    ) -> Tuple[Optional[pd.DataFrame], Optional[pd.DataFrame]]:
        """
        Return (raw_df, adjusted_df).
        Reads from cache if available; fetches and caches otherwise.
        Never silently overwrites existing files.
        """
        raw_path = self._raw_path(symbol, trade_date)
        adj_path = self._adj_path(symbol, trade_date)

        if raw_path.exists() and not force_fetch:
            raw = pd.read_parquet(raw_path)
            adj = pd.read_parquet(adj_path) if adj_path.exists() else raw.copy()
            return raw, adj

        df, meta = self.adapter.fetch(symbol, trade_date)
        if df is None or df.empty:
            logger.warning(f"No candle data for {symbol} {trade_date}: {meta.get('error')}")
            return None, None

        if raw_path.exists():
            raise FileExistsError(
                f"Candle file already exists: {raw_path}. "
                "Use force_fetch=True only for corrections (they are logged)."
            )

        df.to_parquet(raw_path, index=False, compression="snappy")

        adj_df = self._apply_adjustment(df.copy(), symbol, trade_date)
        adj_df.to_parquet(adj_path, index=False, compression="snappy")

        return df, adj_df

    def load_range(
        self,
        symbol: str,
        start: date,
        end: date,
        adjusted: bool = True,
    ) -> pd.DataFrame:
        """Load and concatenate candles for a date range."""
        frames = []
        d = start
        while d <= end:
            raw, adj = self.load(symbol, d)
            df = adj if (adjusted and adj is not None) else raw
            if df is not None and not df.empty:
                frames.append(df)
            d += timedelta(days=1)
        if not frames:
            return pd.DataFrame()
        return pd.concat(frames, ignore_index=True)

    def _apply_adjustment(
        self, df: pd.DataFrame, symbol: str, trade_date: date
    ) -> pd.DataFrame:
        """
        Apply cumulative split/bonus adjustment factor to OHLC and volume.
        Does NOT apply dividend adjustments.
        Factor < 1 adjusts historical prices down (e.g. 2:1 split → factor 0.5).
        """
        factor = self._adjustment_factor(symbol, trade_date)
        if factor == 1.0:
            return df

        for col in ["open", "high", "low", "close"]:
            if col in df.columns:
                df[col] = (df[col] * factor).round(2)
        # Volume is adjusted inversely to price
        if "volume" in df.columns:
            df["volume"] = (df["volume"] / factor).round(0).astype(int)

        df["adj_factor"] = factor
        return df

    def _adjustment_factor(self, symbol: str, trade_date: date) -> float:
        """
        Compute cumulative price adjustment factor from corporate actions
        that have an ex-date on or before trade_date.
        Returns 1.0 if no adjustments apply.
        """
        if self.corp_actions is None or self.corp_actions.empty:
            return 1.0

        sym_actions = self.corp_actions[
            (self.corp_actions["SYMBOL"] == symbol) &
            (self.corp_actions["EX_DATE"] <= trade_date.isoformat())
        ].copy()

        if sym_actions.empty:
            return 1.0

        factor = 1.0
        for _, row in sym_actions.iterrows():
            action_type = row.get("ACTION_TYPE", "")
            if action_type == "SPLIT":
                from_ratio = row.get("RATIO_FROM", 1)
                to_ratio = row.get("RATIO_TO", 1)
                if to_ratio and from_ratio:
                    factor *= from_ratio / to_ratio
            elif action_type == "BONUS":
                bonus = row.get("RATIO_BONUS", 0)
                if bonus:
                    factor *= 1.0 / (1.0 + bonus)

        return round(factor, 8)

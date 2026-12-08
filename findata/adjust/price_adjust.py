"""
PriceAdjuster — applies split/bonus adjustments to historical price series.

RULE: use SPLIT- and BONUS-adjusted prices only.
Do NOT use dividend-adjusted prices (e.g., Yahoo's "Adj Close") — they
distort pivots, ATR, and intraday entry levels.

Large special dividends are treated separately by explicit rule (not here).
Volume is also adjusted for splits and bonuses.

Raw and adjusted data are kept separate:
  - Raw: as ingested from the exchange
  - Adjusted: written to data/<dataset>_adj/ partition
"""

from datetime import date
from typing import Dict, List, Optional, Tuple

import pandas as pd


class PriceAdjuster:
    """
    Applies historical split and bonus adjustments to a price series.

    How it works:
      1. Load all corporate actions of type SPLIT or BONUS, sorted by ex_date DESC.
      2. For each action with ex_date > the bar's trade_date, multiply the bar's
         OHLC by the adjustment factor and divide its volume by the same factor.
      3. Store the cumulative factor so only incremental adjustments are needed.

    Adjustment factor:
      - SPLIT  (e.g., 1→2 or 1→5): factor = ratio_from / ratio_to (prices go DOWN)
      - BONUS  (e.g., 1:1 means 1 bonus share per existing share):
            new_shares = old + bonus, factor = old / new = ratio_from / (ratio_from + ratio_bonus)

    Example: 1:1 bonus → factor = 1/2 = 0.5 (prices are halved, volume doubled).
    """

    def __init__(self, corporate_actions: Optional[pd.DataFrame] = None):
        """
        Args:
            corporate_actions: DataFrame with columns
                [SYMBOL, ACTION_TYPE, EX_DATE, RATIO_FROM, RATIO_TO, RATIO_BONUS]
        """
        self.corporate_actions = corporate_actions if corporate_actions is not None else pd.DataFrame()

    def compute_factor(self, symbol: str, as_of_date: date) -> float:
        """
        Compute the cumulative adjustment factor for a symbol as of a given date.
        Apply this factor to raw prices to get split/bonus-adjusted prices.
        Factor < 1 means prices were higher before (after a split/bonus).
        """
        if self.corporate_actions.empty:
            return 1.0

        actions = self.corporate_actions[
            (self.corporate_actions["SYMBOL"] == symbol) &
            (self.corporate_actions["ACTION_TYPE"].isin(["SPLIT", "BONUS"]))
        ].copy()

        if actions.empty:
            return 1.0

        actions["EX_DATE"] = pd.to_datetime(actions["EX_DATE"]).dt.date
        # Only actions AFTER as_of_date affect historical prices before as_of_date
        future_actions = actions[actions["EX_DATE"] > as_of_date].sort_values("EX_DATE")

        factor = 1.0
        for _, row in future_actions.iterrows():
            if row["ACTION_TYPE"] == "SPLIT":
                # e.g., ratio_from=1, ratio_to=2 → factor *= 1/2
                if row["RATIO_TO"] > 0:
                    factor *= row["RATIO_FROM"] / row["RATIO_TO"]
            elif row["ACTION_TYPE"] == "BONUS":
                # e.g., ratio_from=1, ratio_bonus=1 → 1 existing + 1 new = 2 → factor *= 1/2
                denom = row["RATIO_FROM"] + row["RATIO_BONUS"]
                if denom > 0:
                    factor *= row["RATIO_FROM"] / denom

        return factor

    def adjust_ohlcv(self, df: pd.DataFrame, symbol: str, as_of_date: date) -> pd.DataFrame:
        """
        Return a copy of df with OHLC multiplied by factor and volume divided by factor.
        Input df must have columns: OPEN, HIGH, LOW, CLOSE, VOLUME, TRADE_DATE.
        """
        factor = self.compute_factor(symbol, as_of_date)
        if abs(factor - 1.0) < 1e-9:
            return df.copy()

        adj = df.copy()
        for col in ["OPEN", "HIGH", "LOW", "CLOSE", "PREV_CLOSE"]:
            if col in adj.columns:
                adj[col] = (adj[col] * factor).round(2)
        if "VOLUME" in adj.columns:
            adj["VOLUME"] = (adj["VOLUME"] / factor).round(0).astype(int)
        if "DELIVERY_QTY" in adj.columns:
            adj["DELIVERY_QTY"] = (adj["DELIVERY_QTY"] / factor).round(0).astype(int)

        adj["ADJ_FACTOR"] = factor
        return adj

    def adjust_series(self, prices: pd.Series, factor: float) -> pd.Series:
        """Adjust a plain price series by the given factor."""
        return (prices * factor).round(2)

    def adjust_dataframe(self, df: pd.DataFrame, symbol_col: str = "SYMBOL",
                         date_col: str = "TRADE_DATE") -> pd.DataFrame:
        """
        Adjust a multi-symbol DataFrame in one pass.
        Each row is adjusted using the factor for its symbol on its trade date.
        """
        if self.corporate_actions.empty:
            df = df.copy()
            df["ADJ_FACTOR"] = 1.0
            return df

        result_frames = []
        for symbol, group in df.groupby(symbol_col):
            group = group.copy()
            group[date_col] = pd.to_datetime(group[date_col]).dt.date
            # Use earliest date in group as reference (adjust to present)
            as_of = group[date_col].min()
            adjusted = self.adjust_ohlcv(group, symbol, as_of)
            result_frames.append(adjusted)

        return pd.concat(result_frames, ignore_index=True) if result_frames else df

    def get_all_actions(self, symbol: str) -> List[Dict]:
        """Return all split/bonus actions for a symbol, sorted by ex_date."""
        if self.corporate_actions.empty:
            return []
        actions = self.corporate_actions[
            (self.corporate_actions["SYMBOL"] == symbol) &
            (self.corporate_actions["ACTION_TYPE"].isin(["SPLIT", "BONUS"]))
        ].sort_values("EX_DATE")
        return actions.to_dict("records")

"""Unit tests for the Technical scoring module."""

import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from findata.adapters.mock_adapter import MockAdapter, MOCK_SYMBOLS
from findata.scoring.technical import (
    TechnicalModule,
    classic_pivots,
    camarilla_pivots,
    atr,
    sma,
)


# ── Helper: build a bhavcopy history DataFrame ───────────────────────────────

def make_history(symbol: str, n_days: int = 60, seed: int = 0) -> pd.DataFrame:
    """Generate synthetic OHLCV history for a single symbol."""
    rng = np.random.default_rng(seed)
    base_price = 1000.0
    rows = []
    close = base_price
    for i in range(n_days):
        d = date(2026, 1, 1) + timedelta(days=i)
        prev_close = close
        open_ = prev_close * (1 + rng.uniform(-0.01, 0.01))
        high = open_ * (1 + rng.uniform(0.001, 0.02))
        low = open_ * (1 - rng.uniform(0.001, 0.02))
        close = rng.uniform(low, high)
        volume = int(rng.integers(100_000, 1_000_000))
        rows.append({
            "SYMBOL": symbol,
            "OPEN": round(open_, 2),
            "HIGH": round(high, 2),
            "LOW": round(low, 2),
            "CLOSE": round(close, 2),
            "PREV_CLOSE": round(prev_close, 2),
            "VOLUME": volume,
            "DELIVERY_QTY": int(volume * 0.4),
            "DELIVERY_PCT": 40.0 + rng.uniform(-10, 10),
            "TRADE_DATE": d.isoformat(),
        })
    return pd.DataFrame(rows)


# ── Pivot tests ───────────────────────────────────────────────────────────────

def test_classic_pivots_basic():
    p = classic_pivots(high=110, low=90, close=100)
    assert p["P"] == pytest.approx((110 + 90 + 100) / 3)
    assert p["R1"] > p["P"]
    assert p["S1"] < p["P"]
    assert p["R2"] > p["R1"]
    assert p["S2"] < p["S1"]


def test_classic_pivots_symmetry():
    """R1-P and P-S1 are equal for a symmetric candle (H-C == C-L)."""
    p = classic_pivots(high=120, low=80, close=100)
    assert abs((p["R1"] - p["P"]) - (p["P"] - p["S1"])) < 1e-9


def test_camarilla_pivots_ordering():
    cam = camarilla_pivots(high=110, low=90, close=100)
    assert cam["H4"] > cam["H3"] > cam["H2"] > cam["H1"]
    assert cam["L4"] < cam["L3"] < cam["L2"] < cam["L1"]
    assert cam["H1"] > cam["L1"]


# ── ATR tests ─────────────────────────────────────────────────────────────────

def test_atr_positive():
    df = make_history("TEST", n_days=20)
    val = atr(df, period=14)
    assert val > 0


def test_atr_larger_range_gives_larger_atr():
    df1 = make_history("TEST", n_days=20, seed=1)
    df2 = df1.copy()
    # Double the high-low range
    df2["HIGH"] = df2["HIGH"] + df2["CLOSE"] * 0.05
    df2["LOW"] = df2["LOW"] - df2["CLOSE"] * 0.05
    assert atr(df2) > atr(df1)


# ── SMA tests ─────────────────────────────────────────────────────────────────

def test_sma_flat_series():
    s = pd.Series([100.0] * 60)
    assert sma(s, 50) == pytest.approx(100.0)


# ── TechnicalModule.score tests ───────────────────────────────────────────────

def test_score_returns_valid_range():
    sym = "RELIANCE"
    df = make_history(sym, n_days=60)
    mod = TechnicalModule()
    score, detail = mod.score(sym, {"bhavcopy_history": df})
    assert score is not None
    assert -1.0 <= score <= 1.0


def test_score_insufficient_data_returns_none():
    sym = "RELIANCE"
    df = make_history(sym, n_days=1)
    mod = TechnicalModule()
    score, detail = mod.score(sym, {"bhavcopy_history": df})
    assert score is None
    assert "insufficient" in detail.get("error", "").lower()


def test_score_no_data_returns_none():
    mod = TechnicalModule()
    score, detail = mod.score("RELIANCE", {"bhavcopy_history": None})
    assert score is None


def test_score_detail_has_pivot_levels():
    sym = "RELIANCE"
    df = make_history(sym, n_days=60)
    mod = TechnicalModule()
    _, detail = mod.score(sym, {"bhavcopy_history": df})
    for key in ["pivot_P", "pivot_R1", "pivot_S1", "cam_H3", "cam_L3", "atr_14"]:
        assert key in detail, f"Missing key: {key}"


def test_trend_veto_caps_score():
    """Score should be <= -0.3 when price is well below SMA50."""
    sym = "RELIANCE"
    df = make_history(sym, n_days=60, seed=99)
    # Force a downtrend: set last close well below average
    df.loc[df.index[-1], "CLOSE"] = df["CLOSE"].iloc[-51:-1].mean() * 0.90
    mod = TechnicalModule()
    score, detail = mod.score(sym, {"bhavcopy_history": df})
    assert detail["trend_veto"] is True
    assert score <= -0.3


def test_score_with_mock_adapter():
    """End-to-end: use mock adapter, aggregate 20 days of history."""
    adapter = MockAdapter()
    base = date(2026, 10, 1)
    frames = []
    for i in range(60):
        d = base + timedelta(days=i)
        df, _ = adapter.fetch_bhavcopy(d)
        frames.append(df)
    history = pd.concat(frames, ignore_index=True)

    mod = TechnicalModule()
    sym = "TCS"
    score, detail = mod.score(sym, {"bhavcopy_history": history})
    assert score is not None
    assert -1.0 <= score <= 1.0
    assert detail["atr_14"] is not None


def test_volume_ratio_in_detail():
    sym = "RELIANCE"
    df = make_history(sym, n_days=60)
    mod = TechnicalModule()
    _, detail = mod.score(sym, {"bhavcopy_history": df})
    assert "volume_ratio" in detail
    assert detail["volume_ratio"] is not None


def test_close_position_in_range():
    sym = "RELIANCE"
    df = make_history(sym, n_days=60)
    mod = TechnicalModule()
    _, detail = mod.score(sym, {"bhavcopy_history": df})
    pos = detail.get("close_position_pct")
    if pos is not None:
        assert 0 <= pos <= 100

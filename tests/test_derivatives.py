"""Unit tests for the Derivatives scoring module."""

import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from findata.adapters.mock_adapter import MockAdapter, MOCK_SYMBOLS
from findata.scoring.derivatives import (
    DerivativesModule,
    classify_oi_signal,
    OI_SIGNALS,
    OI_SIGNAL_SCORES,
)


# ── classify_oi_signal tests ─────────────────────────────────────────────────

def test_long_buildup():
    assert classify_oi_signal(price_chg_pct=1.0, oi_chg_pct=5.0) == "long_buildup"


def test_short_buildup():
    assert classify_oi_signal(price_chg_pct=-1.5, oi_chg_pct=3.0) == "short_buildup"


def test_short_covering():
    assert classify_oi_signal(price_chg_pct=0.8, oi_chg_pct=-4.0) == "short_covering"


def test_long_unwinding():
    assert classify_oi_signal(price_chg_pct=-1.0, oi_chg_pct=-3.0) == "long_unwinding"


def test_flat_small_moves():
    assert classify_oi_signal(price_chg_pct=0.1, oi_chg_pct=0.5) == "flat"


def test_oi_signal_scores_range():
    for sig, score in OI_SIGNAL_SCORES.items():
        assert -1.0 <= score <= 1.0


# ── DerivativesModule.score tests ────────────────────────────────────────────

def _make_fo_df(symbol: str, price_chg_pct: float = 1.0, oi_chg_pct: float = 5.0) -> pd.DataFrame:
    base_oi = 1_000_000
    chg_oi = int(base_oi * oi_chg_pct / 100)
    return pd.DataFrame([{
        "SYMBOL": symbol,
        "EXPIRY_DT": "2026-10-30",
        "OPTION_TYPE": "XX",
        "STRIKE_PR": 0,
        "OPEN_INT": base_oi + chg_oi,
        "CHG_IN_OI": chg_oi,
        "PREV_OI": base_oi,
        "CLOSE": 1000.0 * (1 + price_chg_pct / 100),
        "PREV_CLOSE": 1000.0,
        "TRADE_DATE": "2026-10-01",
    }])


def _make_bhavcopy_history(symbol: str, price_chg_pct: float = 1.0) -> pd.DataFrame:
    rows = [
        {"SYMBOL": symbol, "CLOSE": 1000.0, "TRADE_DATE": "2026-09-30"},
        {"SYMBOL": symbol, "CLOSE": 1000.0 * (1 + price_chg_pct / 100), "TRADE_DATE": "2026-10-01"},
    ]
    for col in ["HIGH", "LOW", "OPEN", "VOLUME", "DELIVERY_PCT"]:
        for r in rows:
            r[col] = r["CLOSE"]
    return pd.DataFrame(rows)


def _make_participant_oi(fii_long: int = 2_000_000, fii_short: int = 1_500_000) -> pd.DataFrame:
    return pd.DataFrame([
        {"PARTICIPANT": "FII", "LONG_OI": fii_long, "SHORT_OI": fii_short,
         "NET_OI": fii_long - fii_short, "TRADE_DATE": "2026-10-01"},
        {"PARTICIPANT": "DII", "LONG_OI": 500_000, "SHORT_OI": 400_000,
         "NET_OI": 100_000, "TRADE_DATE": "2026-10-01"},
        {"PARTICIPANT": "CLIENT", "LONG_OI": 1_000_000, "SHORT_OI": 1_100_000,
         "NET_OI": -100_000, "TRADE_DATE": "2026-10-01"},
        {"PARTICIPANT": "PRO", "LONG_OI": 300_000, "SHORT_OI": 400_000,
         "NET_OI": -100_000, "TRADE_DATE": "2026-10-01"},
    ])


def test_ban_returns_none():
    mod = DerivativesModule()
    score, detail = mod.score("RELIANCE", {
        "ban_list": ["RELIANCE"],
        "fo_bhavcopy": _make_fo_df("RELIANCE"),
        "bhavcopy_history": _make_bhavcopy_history("RELIANCE"),
        "participant_oi": _make_participant_oi(),
    })
    assert score is None
    assert detail["banned"] is True


def test_long_buildup_gives_positive_score():
    mod = DerivativesModule()
    score, detail = mod.score("RELIANCE", {
        "ban_list": [],
        "fo_bhavcopy": _make_fo_df("RELIANCE", price_chg_pct=2.0, oi_chg_pct=8.0),
        "bhavcopy_history": _make_bhavcopy_history("RELIANCE", price_chg_pct=2.0),
        "participant_oi": _make_participant_oi(),
    })
    assert score is not None
    assert score > 0
    assert detail["oi_signal"] == OI_SIGNALS["long_buildup"]


def test_short_buildup_gives_negative_score():
    mod = DerivativesModule()
    score, detail = mod.score("RELIANCE", {
        "ban_list": [],
        "fo_bhavcopy": _make_fo_df("RELIANCE", price_chg_pct=-2.0, oi_chg_pct=8.0),
        "bhavcopy_history": _make_bhavcopy_history("RELIANCE", price_chg_pct=-2.0),
        "participant_oi": _make_participant_oi(),
    })
    assert score is not None
    assert score < 0


def test_score_in_valid_range():
    mod = DerivativesModule()
    score, _ = mod.score("RELIANCE", {
        "ban_list": [],
        "fo_bhavcopy": _make_fo_df("RELIANCE"),
        "bhavcopy_history": _make_bhavcopy_history("RELIANCE"),
        "participant_oi": _make_participant_oi(),
    })
    assert score is not None
    assert -1.0 <= score <= 1.0


def test_no_fo_data_still_returns_score():
    """Module should still score (using PCR + FII) even without F&O bhavcopy."""
    mod = DerivativesModule()
    score, detail = mod.score("RELIANCE", {
        "ban_list": [],
        "fo_bhavcopy": None,
        "bhavcopy_history": _make_bhavcopy_history("RELIANCE"),
        "participant_oi": _make_participant_oi(),
    })
    assert score is not None
    assert -1.0 <= score <= 1.0


def test_non_fo_symbol_returns_score():
    """Symbol not in F&O universe → no OI signal but still uses PCR/FII."""
    mod = DerivativesModule()
    fo_df = _make_fo_df("TCS")  # only TCS in F&O
    score, detail = mod.score("HINDUNILVR", {
        "ban_list": [],
        "fo_bhavcopy": fo_df,
        "bhavcopy_history": _make_bhavcopy_history("HINDUNILVR"),
        "participant_oi": _make_participant_oi(),
    })
    assert score is not None


def test_pcr_detail_present():
    mod = DerivativesModule()
    _, detail = mod.score("RELIANCE", {
        "ban_list": [],
        "fo_bhavcopy": _make_fo_df("RELIANCE"),
        "bhavcopy_history": _make_bhavcopy_history("RELIANCE"),
        "participant_oi": _make_participant_oi(),
    })
    assert "pcr_proxy" in detail or "note" in detail


def test_mock_adapter_end_to_end():
    adapter = MockAdapter()
    trade_date = date(2026, 10, 1)
    base = trade_date - timedelta(days=30)

    frames = []
    for i in range(31):
        d = base + timedelta(days=i)
        df, _ = adapter.fetch_bhavcopy(d)
        frames.append(df)
    history = pd.concat(frames, ignore_index=True)

    fo_df, _ = adapter.fetch_fo_bhavcopy(trade_date)
    ban_df, _ = adapter.fetch_ban_list(trade_date)
    poi_df, _ = adapter.fetch_participant_oi(trade_date)
    ban_list = ban_df["SYMBOL"].tolist() if not ban_df.empty else []

    mod = DerivativesModule()
    for sym in ["RELIANCE", "TCS", "INFY"]:
        score, detail = mod.score(sym, {
            "ban_list": ban_list,
            "fo_bhavcopy": fo_df,
            "bhavcopy_history": history,
            "participant_oi": poi_df,
        })
        if sym in ban_list:
            assert score is None
        else:
            assert score is None or -1.0 <= score <= 1.0

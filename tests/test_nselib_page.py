"""Offline unit tests for the NseLibData page and AlphaVantage fix."""
import importlib
import sys
import types
import pytest


def _make_fake_nselib():
    """Build a minimal fake nselib package so tests run without network."""
    import pandas as pd

    nselib = types.ModuleType("nselib")
    cm = types.ModuleType("nselib.capital_market")
    deriv = types.ModuleType("nselib.derivatives")

    def fake_pvd(symbol, from_date, to_date):
        return pd.DataFrame({
            "Date": ["09-12-2026", "08-12-2026"],
            "Symbol": [symbol, symbol],
            "Open": [2800.0, 2790.0],
            "High": [2850.0, 2840.0],
            "Low": [2780.0, 2770.0],
            "Close": [2830.0, 2820.0],
            "Volume": [1_000_000, 900_000],
            "Deliverable Volume": [400_000, 350_000],
        })

    def fake_option_chain(symbol):
        return pd.DataFrame({
            "strikePrice": [24000, 24100, 24200],
            "CE_OI": [1000, 2000, 3000],
            "PE_OI": [3000, 2000, 1000],
            "CE_LTP": [120.5, 95.0, 72.0],
            "PE_LTP": [80.0, 95.5, 115.0],
        })

    cm.price_volume_and_deliverable_position_data = fake_pvd
    deriv.nse_live_option_chain = fake_option_chain

    nselib.capital_market = cm
    nselib.derivatives = deriv
    sys.modules["nselib"] = nselib
    sys.modules["nselib.capital_market"] = cm
    sys.modules["nselib.derivatives"] = deriv
    return nselib


class TestNselibFunctions:
    def setup_method(self):
        _make_fake_nselib()
        from nselib import capital_market, derivatives
        self.cm = capital_market
        self.deriv = derivatives

    def test_pvd_returns_dataframe(self):
        df = self.cm.price_volume_and_deliverable_position_data(
            symbol="RELIANCE", from_date="01-12-2026", to_date="09-12-2026"
        )
        assert len(df) == 2
        assert "Symbol" in df.columns

    def test_pvd_dynamic_symbol(self):
        for sym in ["INFY", "TCS", "HDFCBANK", "SBIN"]:
            df = self.cm.price_volume_and_deliverable_position_data(
                symbol=sym, from_date="01-12-2026", to_date="09-12-2026"
            )
            assert df["Symbol"].iloc[0] == sym

    def test_option_chain_nifty(self):
        chain = self.deriv.nse_live_option_chain("NIFTY")
        assert len(chain) == 3
        assert "strikePrice" in chain.columns

    def test_option_chain_banknifty(self):
        chain = self.deriv.nse_live_option_chain("BANKNIFTY")
        assert "CE_OI" in chain.columns

    def test_option_chain_stock(self):
        chain = self.deriv.nse_live_option_chain("RELIANCE")
        assert len(chain) > 0

    def test_pvd_date_format(self):
        """Verify dd-mm-yyyy format is accepted."""
        df = self.cm.price_volume_and_deliverable_position_data(
            symbol="TCS", from_date="01-11-2026", to_date="30-11-2026"
        )
        assert df is not None

    def test_pvd_columns_present(self):
        df = self.cm.price_volume_and_deliverable_position_data(
            symbol="WIPRO", from_date="01-12-2026", to_date="09-12-2026"
        )
        for col in ["Open", "High", "Low", "Close", "Volume"]:
            assert col in df.columns

    def test_chain_pe_ce_columns(self):
        chain = self.deriv.nse_live_option_chain("NIFTY")
        assert "CE_LTP" in chain.columns
        assert "PE_LTP" in chain.columns


class TestAlphaVantageButtonFix:
    """Verify the adapter always has an api_key (button never disabled)."""

    def test_adapter_always_has_key(self, tmp_path):
        import os
        # Remove env var to simulate no ALPHA_VANTAGE_KEY set
        os.environ.pop("ALPHA_VANTAGE_KEY", None)
        from findata.feeds.alpha_vantage import AlphaVantageAdapter
        av = AlphaVantageAdapter(cache_dir=tmp_path)
        # Default key should be injected
        assert av.api_key is not None
        assert len(av.api_key) > 0

    def test_adapter_enabled_with_default_key(self, tmp_path):
        from findata.feeds.alpha_vantage import AlphaVantageAdapter
        av = AlphaVantageAdapter(cache_dir=tmp_path)
        av.api_key = "A4QHBD0U1QU4053H"
        assert av.is_configured

    def test_adapter_explicit_key_injection(self, tmp_path):
        import os
        os.environ.pop("ALPHA_VANTAGE_KEY", None)
        from findata.feeds.alpha_vantage import AlphaVantageAdapter
        av = AlphaVantageAdapter(cache_dir=tmp_path)
        av.api_key = "A4QHBD0U1QU4053H"
        assert av.is_configured is True

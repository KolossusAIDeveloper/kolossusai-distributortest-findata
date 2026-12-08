"""
Transaction cost model for the backtest engine.

All rates are loaded from config/config.yaml (costs section).
Never hard-code rates here — the config file is the single source of truth.

Intraday trade costs (per side, as % of trade value):
  Entry side : brokerage + stamp_duty + exchange_txn + sebi_fee + GST(on brokerage)
  Exit side  : brokerage + STT(intraday, on sell) + exchange_txn + sebi_fee + GST(on brokerage)
  Slippage   : configurable by liquidity tier (tier1/tier2/tier3), applied both sides
"""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class CostConfig:
    brokerage_pct: float = 0.03         # each side
    stt_intraday_pct: float = 0.025     # sell side only
    exchange_txn_charge_pct: float = 0.00345
    gst_on_brokerage_pct: float = 18.0  # applied to brokerage value
    stamp_duty_buy_pct: float = 0.003   # buy side only
    sebi_turnover_fee_pct: float = 0.0001
    slippage_tier1_pct: float = 0.05    # liquid (Nifty 50)
    slippage_tier2_pct: float = 0.10    # mid-liquid
    slippage_tier3_pct: float = 0.15    # less liquid

    @classmethod
    def from_yaml(cls, cfg: dict) -> "CostConfig":
        c = cfg.get("costs", {})
        return cls(
            brokerage_pct=c.get("brokerage_pct", 0.03),
            stt_intraday_pct=c.get("stt_intraday_pct", 0.025),
            exchange_txn_charge_pct=c.get("exchange_txn_charge_pct", 0.00345),
            gst_on_brokerage_pct=c.get("gst_on_brokerage_pct", 18.0),
            stamp_duty_buy_pct=c.get("stamp_duty_buy_pct", 0.003),
            sebi_turnover_fee_pct=c.get("sebi_turnover_fee_pct", 0.0001),
            slippage_tier1_pct=c.get("slippage_tier1_pct", 0.05),
            slippage_tier2_pct=c.get("slippage_tier2_pct", 0.10),
            slippage_tier3_pct=c.get("slippage_tier3_pct", 0.15),
        )


def compute_trade_cost(
    entry_price: float,
    exit_price: float,
    quantity: int,
    cost_cfg: CostConfig,
    liquidity_tier: int = 1,
) -> dict:
    """
    Compute all-in cost for one round-trip intraday trade.

    Returns
    -------
    dict with:
      entry_value, exit_value,
      brokerage_total, stt, exchange_charges, gst, stamp_duty, sebi_fee,
      slippage_cost, total_cost, total_cost_pct (of avg trade value)
    """
    slippage_pct = {
        1: cost_cfg.slippage_tier1_pct,
        2: cost_cfg.slippage_tier2_pct,
        3: cost_cfg.slippage_tier3_pct,
    }.get(liquidity_tier, cost_cfg.slippage_tier1_pct)

    # Apply slippage: entry fills higher, exit fills lower
    actual_entry = entry_price * (1 + slippage_pct / 100)
    actual_exit = exit_price * (1 - slippage_pct / 100)

    entry_value = actual_entry * quantity
    exit_value = actual_exit * quantity
    turnover = entry_value + exit_value

    # Brokerage (both sides)
    brokerage = turnover * cost_cfg.brokerage_pct / 100
    gst = brokerage * cost_cfg.gst_on_brokerage_pct / 100

    # STT — intraday: only on sell side
    stt = exit_value * cost_cfg.stt_intraday_pct / 100

    # Exchange transaction charges (both sides)
    exchange = turnover * cost_cfg.exchange_txn_charge_pct / 100

    # Stamp duty — buy side only
    stamp = entry_value * cost_cfg.stamp_duty_buy_pct / 100

    # SEBI turnover fee
    sebi = turnover * cost_cfg.sebi_turnover_fee_pct / 100

    # Slippage cost
    slip_cost = (entry_price - actual_entry) * quantity + (actual_exit - exit_price) * quantity
    # slip_cost is negative (we lose on both sides)
    slip_cost = abs(entry_price * slippage_pct / 100 * quantity) + \
                abs(exit_price * slippage_pct / 100 * quantity)

    total_cost = brokerage + gst + stt + exchange + stamp + sebi + slip_cost
    avg_trade_value = (entry_value + exit_value) / 2
    total_cost_pct = (total_cost / avg_trade_value * 100) if avg_trade_value > 0 else 0.0

    return {
        "entry_value": round(entry_value, 2),
        "exit_value": round(exit_value, 2),
        "actual_entry": round(actual_entry, 2),
        "actual_exit": round(actual_exit, 2),
        "brokerage": round(brokerage, 2),
        "gst": round(gst, 2),
        "stt": round(stt, 2),
        "exchange_charges": round(exchange, 2),
        "stamp_duty": round(stamp, 2),
        "sebi_fee": round(sebi, 2),
        "slippage_cost": round(slip_cost, 2),
        "total_cost": round(total_cost, 2),
        "total_cost_pct": round(total_cost_pct, 4),
    }

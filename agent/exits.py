"""Paper exit rules: per-trade profit target.

User-set 26 Dec 2026: close/realise a paper position when unrealised
profit reaches +5% of that position's stake (PROFIT_TARGET_PCT).
Checked only at tick/scan boundaries, like the drawdown stop, so a
fill can overshoot the target; nothing here places orders.
"""
import math

from .parameters import PROFIT_TARGET_PCT


def unrealised_profit_pct(entry_price, current_price):
    """Mark-to-market profit as a fraction of stake.

    Stake buys stake/entry_price units, so profit/stake =
    current/entry - 1 regardless of stake size. Invalid prices
    return None rather than a fabricated number.
    """
    for v in (entry_price, current_price):
        if isinstance(v, bool) or not isinstance(v, (int, float)) \
                or not math.isfinite(v) or v <= 0:
            return None
    return current_price / entry_price - 1.0


def take_profit_due(entry_price, current_price,
                    target_pct=PROFIT_TARGET_PCT):
    """True when unrealised profit >= target fraction of stake."""
    if isinstance(target_pct, bool) \
            or not isinstance(target_pct, (int, float)) \
            or not math.isfinite(target_pct) or target_pct <= 0:
        raise ValueError("target_pct must be a finite number > 0")
    pct = unrealised_profit_pct(entry_price, current_price)
    return pct is not None and pct >= target_pct

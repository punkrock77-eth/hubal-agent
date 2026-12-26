"""Paper race mode: predicted.gg-style races, simulated honestly.

Lessons encoded here come from two real paper races run 22-23 Dec 2026
(make.fun predicted.gg bounties, $100k paper per fresh agent):

- Tidewater (crypto): hit its drawdown stop and finished flat at
  $99,208 (-0.79%, MPPM -2.958). The stop was only checked once per
  15-minute tick, so the exit price overshot the stop level.
- Harborlight (stocks): finished ~$100,076 (+0.076%, MPPM positive),
  outside the paid top 25 at last check; official result pending.

Race rules modelled: venue fee 0.1% of notional per trade (entry AND
exit), stops evaluated only at tick boundaries (intra-tick breaches do
not exit; the exit fills at the tick price, which can be far past the
stop), scoring by MPPM with gamma=10, paid places only when MPPM > 0.

This module is paper simulation only. It places no orders, holds no
keys, and touches no wallet. It also proves no edge: with gamma=10,
MPPM punishes variance so hard that a flat book scores ~0 and most
active books score negative, which matches both real races above.
"""
import math
from dataclasses import dataclass, field

from .exits import take_profit_due
from .parameters import (DEFAULT_PROFILE, DRAWDOWN_STOP_PCT,
                         PROFIT_TARGET_PCT, PROFILES)
from .strategy import kelly


@dataclass
class RaceConfig:
    # Aggressive profile is the default (user-set 26 Dec 2026):
    # 3% per position, 15% total, half-Kelly, -10% drawdown stop,
    # +5% profit target per trade. Moderate/conservative remain
    # available via RaceConfig.from_profile(name). Honest risk:
    # aggressive sizing hit the drawdown stop in the Polymarket
    # backtest; MPPM gamma=10 punishes this variance hard.
    profile: str = DEFAULT_PROFILE
    bankroll: float = 100_000.0
    fee_rate: float = 0.001        # 0.1% of notional, per trade
    tick_minutes: int = 15         # stops checked only at tick boundaries
    gamma: float = 10.0            # MPPM risk aversion used by the race
    drawdown_stop_pct: float = DRAWDOWN_STOP_PCT  # halt + flatten at -10% from peak (user-set)
    profit_target_pct: float = PROFIT_TARGET_PCT  # take-profit per position at +5% of stake (user-set)
    max_position_pct: float = 0.03     # aggressive default, fraction of bankroll
    max_total_exposure_pct: float = 0.15
    kelly_fraction: float = 0.5        # half-Kelly, aggressive default

    @classmethod
    def from_profile(cls, name=DEFAULT_PROFILE, **overrides):
        if name not in PROFILES:
            raise ValueError(f"unknown profile {name!r}; "
                             f"choose from {sorted(PROFILES)}")
        prof = PROFILES[name]
        kw = {"profile": name,
              "max_position_pct": prof["confirmed_max_stake_pct"],
              "max_total_exposure_pct": prof["max_total_exposure_pct"],
              "kelly_fraction": prof["kelly_fraction"],
              "drawdown_stop_pct": prof["drawdown_stop_pct"],
              "profit_target_pct": prof["profit_target_pct"]}
        kw.update(overrides)
        return cls(**kw).validate()

    def validate(self):
        if self.profile not in PROFILES:
            raise ValueError(f"unknown profile {self.profile!r}")
        for name in ("bankroll", "fee_rate", "gamma"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)) \
                    or not math.isfinite(v) or v < 0:
                raise ValueError(f"{name} must be a finite number >= 0")
        if self.bankroll <= 0:
            raise ValueError("bankroll must be > 0")
        if not isinstance(self.tick_minutes, int) or self.tick_minutes <= 0:
            raise ValueError("tick_minutes must be a positive integer")
        for name in ("drawdown_stop_pct", "profit_target_pct", "max_position_pct",
                     "max_total_exposure_pct", "kelly_fraction"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, (int, float)) \
                    or not math.isfinite(v) or not 0 < v <= 1:
                raise ValueError(f"{name} must be in (0, 1]")
        if self.max_position_pct > self.max_total_exposure_pct:
            raise ValueError("max_position_pct cannot exceed max_total_exposure_pct")
        return self


def mppm(returns, gamma=10.0, risk_free=0.0):
    """Manipulation-Proof Performance Measure (Goetzmann et al.).

    MPPM = (1/(1-gamma)) * ln( mean( ((1+r)/(1+rf))^(1-gamma) ) )

    Per-period (per-tick) form, not annualised: the race compares
    agents over the same window, so a common annualisation factor
    would not change ranks. gamma=10 means variance and drawdowns are
    punished heavily; a flat book scores exactly 0. Returns are
    per-tick simple returns of total equity. A tick return <= -100%
    (ruin) returns -inf rather than raising.
    """
    rs = [float(r) for r in returns]
    if not rs:
        return 0.0
    if any(not math.isfinite(r) for r in rs):
        raise ValueError("returns must be finite")
    if gamma == 1.0:
        raise ValueError("gamma must not be 1 (log utility limit)")
    terms = []
    for r in rs:
        growth = (1.0 + r) / (1.0 + risk_free)
        if growth <= 0:
            return float("-inf")
        terms.append(growth ** (1.0 - gamma))
    return math.log(sum(terms) / len(terms)) / (1.0 - gamma)


def race_stake(cfg, fair, price, current_exposure=0.0):
    """Conservative race sizing: quarter-Kelly, hard per-position and
    total-exposure caps, and the entry fee is charged against the edge
    first (a 0.1% fee on notional needs edge > fee/price just to break
    even before the exit fee). Returns stake in currency, 0 = skip."""
    cfg.validate()
    if not (0 < price < 1) or not (0 < fair < 1):
        return 0.0
    if fair - price <= cfg.fee_rate / price:  # edge must clear entry fee
        return 0.0
    stake = cfg.bankroll * kelly(fair, price) * cfg.kelly_fraction
    stake = min(stake, cfg.bankroll * cfg.max_position_pct)
    room = cfg.bankroll * cfg.max_total_exposure_pct - current_exposure
    stake = min(stake, max(0.0, room))
    return round(stake, 2) if stake > 0 else 0.0


@dataclass
class _Position:
    symbol: str
    units: float
    entry_price: float


@dataclass
class RaceResult:
    final_equity: float
    total_return_pct: float
    mppm: float
    fees_paid: float
    stopped_out: bool
    stop_tick: object          # int tick index or None
    max_drawdown_pct: float
    take_profits: int = 0      # positions closed at the profit target
    equity_curve: list = field(default_factory=list)
    trades: list = field(default_factory=list)


def simulate_race(cfg, ticks, entries):
    """Simulate one paper race.

    ticks: list of dicts {symbol: price} at each tick boundary, in
    order. Prices between ticks are invisible to the simulator, exactly
    like the real race: a stop breached intra-tick exits at the next
    tick price, overshoot included.
    entries: list of (tick_index, symbol, stake) paper buys executed at
    that tick's price, fee charged on notional. Positions still open
    after the last tick are marked (not sold, no exit fee) at the last
    price. A position whose unrealised profit reaches
    +profit_target_pct of its stake at a tick boundary is closed
    there (take-profit, exit fee charged, fill may overshoot). If equity at a tick boundary is at/below
    peak*(1-drawdown_stop_pct), everything is flattened at that tick's
    prices (exit fees charged) and no further entries are taken.
    """
    cfg.validate()
    if not ticks:
        raise ValueError("ticks must be non-empty")
    cash = cfg.bankroll
    positions = {}
    fees = 0.0
    trades = []
    equity_curve = []
    peak = cfg.bankroll
    max_dd = 0.0
    stopped_out = False
    stop_tick = None
    take_profits = 0
    by_tick = {}
    for tick_idx, symbol, stake in entries:
        if not isinstance(tick_idx, int) or not 0 <= tick_idx < len(ticks):
            raise ValueError(f"entry tick {tick_idx!r} out of range")
        if stake <= 0 or not math.isfinite(stake):
            raise ValueError("entry stake must be positive and finite")
        by_tick.setdefault(tick_idx, []).append((symbol, float(stake)))

    def equity(prices):
        return cash + sum(p.units * prices[p.symbol] for p in positions.values())

    for i, prices in enumerate(ticks):
        for symbol, price in prices.items():
            if not math.isfinite(price) or price <= 0:
                raise ValueError(f"tick {i} price for {symbol!r} must be > 0")
        if not stopped_out:
            for symbol, stake in by_tick.get(i, []):
                if symbol not in prices:
                    raise ValueError(f"tick {i} has no price for {symbol!r}")
                fee = stake * cfg.fee_rate
                if stake + fee > cash:
                    trades.append({"tick": i, "symbol": symbol, "side": "skip",
                                   "reason": "insufficient cash"})
                    continue
                cash -= stake + fee
                fees += fee
                units = stake / prices[symbol]
                pos = positions.get(symbol)
                if pos is None:
                    positions[symbol] = _Position(symbol, units, prices[symbol])
                else:
                    total = pos.units + units
                    pos.entry_price = (pos.units * pos.entry_price
                                       + units * prices[symbol]) / total
                    pos.units = total
                trades.append({"tick": i, "symbol": symbol, "side": "buy",
                               "stake": round(stake, 2), "fee": round(fee, 4),
                               "price": prices[symbol]})
        if not stopped_out:
            # Profit target, checked at the tick boundary like the
            # stop: close a position whose unrealised profit reached
            # +profit_target_pct of its stake (fill may overshoot).
            for symbol, pos in list(positions.items()):
                if symbol in prices and take_profit_due(
                        pos.entry_price, prices[symbol],
                        cfg.profit_target_pct):
                    proceeds = pos.units * prices[symbol]
                    fee = proceeds * cfg.fee_rate
                    cash += proceeds - fee
                    fees += fee
                    take_profits += 1
                    trades.append({"tick": i, "symbol": symbol,
                                   "side": "take_profit",
                                   "proceeds": round(proceeds, 2),
                                   "fee": round(fee, 4),
                                   "price": prices[symbol]})
                    del positions[symbol]
        eq = equity(prices)
        peak = max(peak, eq)
        dd = (peak - eq) / peak if peak > 0 else 0.0
        max_dd = max(max_dd, dd)
        if not stopped_out and positions and dd >= cfg.drawdown_stop_pct:
            # Stop evaluated only here, at the tick boundary: the exit
            # price is this tick's price however far past the stop it is.
            for symbol, pos in list(positions.items()):
                proceeds = pos.units * prices[symbol]
                fee = proceeds * cfg.fee_rate
                cash += proceeds - fee
                fees += fee
                trades.append({"tick": i, "symbol": symbol, "side": "stop_exit",
                               "proceeds": round(proceeds, 2),
                               "fee": round(fee, 4), "price": prices[symbol]})
            positions.clear()
            stopped_out = True
            stop_tick = i
            eq = cash
        equity_curve.append(round(eq, 2))

    returns = []
    prev = cfg.bankroll
    for eq in equity_curve:
        returns.append(eq / prev - 1.0 if prev > 0 else -1.0)
        prev = eq
    final = equity_curve[-1]
    return RaceResult(
        final_equity=final,
        total_return_pct=round((final / cfg.bankroll - 1.0) * 100.0, 4),
        mppm=mppm(returns, gamma=cfg.gamma),
        fees_paid=round(fees, 2),
        stopped_out=stopped_out,
        stop_tick=stop_tick,
        take_profits=take_profits,
        max_drawdown_pct=round(max_dd * 100.0, 4),
        equity_curve=equity_curve,
        trades=trades,
    )

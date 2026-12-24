import math
from .models import Market, Decision

def clamp(x, lo=0.01, hi=0.99): return max(lo, min(hi, x))

def estimate_fair(m: Market):
    """Transparent heuristic, NOT a proven edge.

    Starts from market implied probability (markets are usually well
    calibrated) and applies small, capped adjustments:
    - momentum: 24h price change, damped (trend continuation is weak)
    - favourite-longshot shrinkage: pull extremes slightly to 0.5
    - spread penalty: wide spread = less trustworthy price, shrink more
    Every adjustment is returned in reasons for audit.
    """
    p = clamp(m.yes_price)
    reasons = [f"implied={p:.3f}"]
    mom = max(-0.03, min(0.03, 0.25 * m.price_change_24h))
    if abs(mom) > 0.001:
        reasons.append(f"momentum_adj={mom:+.3f} (24h change {m.price_change_24h:+.3f}, damped x0.25, capped 0.03)")
    shrink = 0.04 * (0.5 - p)
    reasons.append(f"longshot_shrink={shrink:+.3f}")
    spread_pen = 0.0
    if m.spread is not None and m.spread > 0.05:
        spread_pen = max(-0.02, min(0.02, -(m.spread - 0.05) * (p - 0.5)))  # shrink to 0.5, capped
        reasons.append(f"wide_spread={m.spread:.3f} shrink_adj={spread_pen:+.3f}")
    fair = clamp(p + mom + shrink + spread_pen)
    reasons.append(f"fair={fair:.3f}")
    return fair, reasons

def kelly(p_win: float, price: float) -> float:
    """Kelly fraction for buying a binary contract at `price` paying 1."""
    if price <= 0 or price >= 1: return 0.0
    b = (1.0 - price) / price
    f = (p_win * b - (1.0 - p_win)) / b
    return max(0.0, f)

def decide(m: Market, bankroll=1000.0, min_edge=0.03, kelly_cap=0.25,
           max_stake_pct=0.02, min_liquidity=1000.0, max_spread=0.10,
           min_probability=0.0, max_probability=1.0) -> Decision:
    fair, reasons = estimate_fair(m)
    # Evaluate both sides, take larger edge
    yes_edge = fair - m.yes_price
    no_fair = 1.0 - fair
    no_edge = no_fair - (m.no_price if m.no_price is not None else 1-m.yes_price)
    if yes_edge >= no_edge:
        side, implied, fair_side, edge = "YES", m.yes_price, fair, yes_edge
    else:
        side, implied, fair_side, edge = "NO", (m.no_price or 1-m.yes_price), no_fair, no_edge
    reasons.append(f"side={side} edge={edge:+.3f} min_edge={min_edge}")
    if 0 < implied < 1:
        ev = fair_side * (1.0 / implied - 1.0) - (1.0 - fair_side)
        reasons.append(f"ev_per_unit={ev:+.4f} (fair {fair_side:.3f} vs price {implied:.3f})")
    action, stake, kf = "SKIP", 0.0, 0.0
    if not (min_probability <= implied <= max_probability):
        reasons.append(f"skip: implied {implied:.3f} outside probability band "
                       f"[{min_probability:.2f}, {max_probability:.2f}]")
    elif m.liquidity < min_liquidity:
        reasons.append(f"skip: liquidity {m.liquidity:.0f} < {min_liquidity:.0f}")
    elif m.spread is not None and m.spread > max_spread:
        reasons.append(f"skip: spread {m.spread:.3f} > {max_spread}")
    elif edge < min_edge:
        reasons.append("skip: edge below threshold (no proven mispricing)")
    else:
        kf = min(kelly(fair_side, implied), kelly_cap)
        stake = round(min(bankroll * kf * 0.5, bankroll * max_stake_pct), 2)  # half-Kelly, capped
        if stake <= 0:
            reasons.append("skip: Kelly stake zero")
        else:
            action = "PAPER_BUY"
            reasons.append(f"half-Kelly capped stake={stake} (kelly={kf:.3f}, cap {max_stake_pct:.0%} bankroll)")
    return Decision(m.venue, m.market_id, m.question, side, round(implied,4),
                    round(fair_side,4), round(edge,4), round(kf,4), stake, action, reasons)

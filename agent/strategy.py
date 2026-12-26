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

def decide(m: Market, bankroll=1000.0, min_edge=0.03, kelly_cap=None,
           max_stake_pct=0.02, min_liquidity=1000.0, max_spread=0.10,
           min_probability=0.0, max_probability=1.0,
           fundamentals=None, orientation=1, crowd=None,
           phase="none", surprise_sign=0) -> Decision:
    """fundamentals: optional agent.fundamentals.FundamentalModifier.
    orientation: +1 if YES is the risk-on outcome the fundamental score
    is signed for, -1 if YES is risk-off, 0 if unknown (then only the
    blackout/size-cut parts apply, never a probability shift)."""
    if orientation not in (-1, 0, 1):
        raise ValueError("orientation must be -1, 0 or 1")
    fair, reasons = estimate_fair(m)
    size_multiplier = 1.0
    if fundamentals is not None:
        reasons += fundamentals.reasons
        if orientation:
            shift = fundamentals.prob_shift * orientation
            fair = clamp(fair + shift)
            reasons.append(f"fundamental_shift={shift:+.3f} fair={fair:.3f}")
        size_multiplier = fundamentals.size_multiplier
    contrarian_skip = False
    if crowd is not None and fundamentals is not None and orientation:
        # Contrarian layer: crowded price vs fundamental direction.
        # Needs a known orientation; with orientation 0 we cannot sign
        # the fundamental score in YES terms, so no contrarian action.
        from .fundamentals import crowding_signal, assess_contrarian
        crowding = crowding_signal(m.yes_price, m.price_change_24h, crowd)
        assess = assess_contrarian(
            crowding, fundamentals.score * orientation,
            phase=phase, surprise_sign=surprise_sign * orientation)
        reasons += assess.reasons
        if assess.prob_shift_yes:
            fair = clamp(fair + assess.prob_shift_yes)
            reasons.append(f"contrarian_shift={assess.prob_shift_yes:+.3f} "
                           f"fair={fair:.3f}")
        size_multiplier *= assess.size_multiplier
        contrarian_skip = assess.skip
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
    if contrarian_skip:
        reasons.append("skip: contrarian guard (fact surprise against "
                       "the crowd, price discovery in progress)")
    elif fundamentals is not None and fundamentals.blackout:
        reasons.append("skip: fundamental blackout (high-impact news or "
                       "unresolved severe political event)")
    elif not (min_probability <= implied <= max_probability):
        reasons.append(f"skip: implied {implied:.3f} outside probability band "
                       f"[{min_probability:.2f}, {max_probability:.2f}]")
    elif m.liquidity < min_liquidity:
        reasons.append(f"skip: liquidity {m.liquidity:.0f} < {min_liquidity:.0f}")
    elif m.spread is not None and m.spread > max_spread:
        reasons.append(f"skip: spread {m.spread:.3f} > {max_spread}")
    elif m.spread is not None and 0 < implied < 1 and \
            m.spread > 0.25 * min(implied, 1.0 - implied):
        # Relative-spread guard: an absolute 0.10 spread cap is lax on a
        # 0.95 favourite (the whole upside is 0.05). If crossing the
        # spread costs more than a quarter of the smaller side's value,
        # the quoted price is not trustworthy enough to size on.
        reasons.append(f"skip: spread {m.spread:.3f} > 25% of smaller side "
                       f"{min(implied, 1.0 - implied):.3f} (thin book)")
    elif edge < min_edge:
        reasons.append("skip: edge below threshold (no proven mispricing)")
    else:
        # Sizing alignment: half-Kelly stake% = kf/2, so a kelly_cap above
        # 2*max_stake_pct can never bind (the old 0.25 default vs 2% cap was
        # a dead parameter; the flat cap decided almost every stake).
        # Default kelly_cap is therefore derived as 2*max_stake_pct, which
        # leaves every stake numerically unchanged and makes the binding
        # constraint explicit in the reason string.
        eff_kelly_cap = 2.0 * max_stake_pct if kelly_cap is None else kelly_cap
        raw_kf = kelly(fair_side, implied)
        kf = min(raw_kf, eff_kelly_cap)
        stake = round(min(bankroll * kf * 0.5,
                          bankroll * max_stake_pct) * size_multiplier, 2)
        # half-Kelly, per-market cap, then fundamental size multiplier
        # (<=1.25; basket/group/daily caps still apply afterwards)
        if stake <= 0:
            reasons.append("skip: Kelly stake zero")
        else:
            action = "PAPER_BUY"
            binds = "per-market cap" if raw_kf > eff_kelly_cap else "half-Kelly"
            reasons.append(f"half-Kelly capped stake={stake} "
                           f"(fundamental size x{size_multiplier:.2f}, kelly={kf:.3f}, "
                           f"kelly_cap={eff_kelly_cap:.3f}, cap {max_stake_pct:.0%} bankroll, "
                           f"binding={binds})")
    return Decision(m.venue, m.market_id, m.question, side, round(implied,4),
                    round(fair_side,4), round(edge,4), round(kf,4), stake, action, reasons,
                    group=m.group)


def apply_basket_cap(decisions, bankroll, max_total_exposure_pct):
    """Enforce the total-exposure (basket) cap across one scan's decisions.

    Decisions are taken in the order given (callers sort by edge desc, so
    the strongest edges keep their stake). A PAPER_BUY that would push
    cumulative stake over bankroll*max_total_exposure_pct is demoted to
    SKIP with stake 0 and an explicit reason, so the paper ledger records
    what the cap actually allowed instead of uncapped intent. Mutates and
    returns the list. This is the single implementation used by the CLI
    and the MCP server; previously only the CLI enforced the cap and the
    MCP/paper-ledger path recorded stakes above it.
    """
    cap = bankroll * max_total_exposure_pct
    exposure = 0.0
    for d in decisions:
        if d.action != "PAPER_BUY":
            continue
        if exposure + d.stake > cap:
            d.reasons.append(
                f"skip: basket cap {max_total_exposure_pct:.0%} bankroll "
                f"({cap:.2f}) would be exceeded "
                f"(exposure {exposure:.2f} + stake {d.stake:.2f})")
            d.action = "SKIP"
            d.stake = 0.0
        else:
            exposure += d.stake
    return decisions


def apply_correlation_cap(decisions, bankroll, max_group_exposure_pct):
    """Cap exposure per correlation group (same event / neg-risk basket).

    Backtest lesson (24 Dec 2026): predict.fun's 187 in-band markets and
    Kalshi's same-day temperature strikes are correlated submarkets, so
    n overstates the independent sample and a basket of them is one bet
    wearing many hats. Decisions are taken in the order given (callers
    sort by edge desc); a PAPER_BUY that would push its group's stake
    over bankroll*max_group_exposure_pct is demoted to SKIP/stake 0
    with an explicit reason. Ungrouped decisions (group == "") each
    count as their own group. Run this BEFORE apply_basket_cap.
    """
    cap = bankroll * max_group_exposure_pct
    exposure = {}
    for d in decisions:
        if d.action != "PAPER_BUY":
            continue
        key = d.group or f"{d.venue}:{d.market_id}"
        used = exposure.get(key, 0.0)
        if used + d.stake > cap:
            d.reasons.append(
                f"skip: correlation cap {max_group_exposure_pct:.0%} bankroll "
                f"({cap:.2f}) for group {key!r} would be exceeded "
                f"(group exposure {used:.2f} + stake {d.stake:.2f})")
            d.action = "SKIP"
            d.stake = 0.0
        else:
            exposure[key] = used + d.stake
    return decisions


def apply_daily_loss_cap(decisions, bankroll, max_daily_loss_pct,
                         realized_pnl_today=0.0, committed_stake_today=0.0):
    """Enforce max_daily_loss_pct, previously validated but never used.

    Worst-case accounting: today's realized loss plus stake already
    committed today (from the paper ledger) plus new stake in this scan
    may not exceed bankroll*max_daily_loss_pct. A binary contract can
    lose its full stake, so committed stake counts at 100%. Realized
    profit does NOT raise the budget (conservative). Buys that would
    breach the remaining budget are demoted to SKIP/stake 0.
    """
    cap = bankroll * max_daily_loss_pct
    used = max(0.0, -float(realized_pnl_today)) + max(0.0, float(committed_stake_today))
    remaining = cap - used
    for d in decisions:
        if d.action != "PAPER_BUY":
            continue
        if d.stake > remaining:
            d.reasons.append(
                f"skip: daily loss cap {max_daily_loss_pct:.0%} bankroll "
                f"({cap:.2f}) would be exceeded (used today {used:.2f}, "
                f"remaining {max(remaining,0.0):.2f}, stake {d.stake:.2f})")
            d.action = "SKIP"
            d.stake = 0.0
        else:
            remaining -= d.stake
            used += d.stake
    return decisions

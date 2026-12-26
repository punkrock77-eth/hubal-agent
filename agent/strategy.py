"""Unified decision pipeline (restructured 26 Dec 2026).

One market flows through fixed stages, each appending reasons and
auditable reason codes; no stage reaches around another:

  1. scan price      implied probability + capped heuristic adjustments
                     (momentum, longshot shrink, spread shrink)
  2. venue calibration  favourite-band haircut from backtest gaps
                     (agent/parameters.py, measured per venue)
  3. crowding        crowded-trade detection (price/momentum/volume)
  4. fundamentals    insider/news/macro/politics modifier, oriented,
                     shift capped at 5pp, size never raised above base
  5. news state      PRE_NEWS/BLACKOUT/FACT/POST_FACT execution state
                     machine with cross-confirmation (decide_news);
                     when active it supersedes the legacy contrarian
                     assessment so shifts are never double-counted
  6. contrarian      legacy divergence assessment (only when no news
                     decision is supplied), extra shift capped at 3pp
  7. model probability  fair = clamp(price + all shifts), total
                     non-price shift capped at 8pp
  8. sizing          half-Kelly on a half-shrunk edge, per-market cap,
                     size multipliers clamped to [0, 1]
  9. guards          blackout, probability band, liquidity, spread
                     (absolute + relative), min edge; basket /
                     correlation / daily-loss caps run afterwards in
                     agent/pipeline.py over the whole scan

Paper only. Nothing here places orders or claims a proven edge; the
backtests say price is usually calibrated within noise, so SKIP is
the expected output.
"""
import math
from .models import Market, Decision
from .parameters import (CONFIRMED_KELLY_EDGE_SHRINK, CONFIRMED_MAX_STAKE_PCT,
                         CONFIRMED_MIN_EDGE, CONFIRMED_SIZE_CAP,
                         KELLY_EDGE_SHRINK, KELLY_FRACTION, LONGSHOT_SHRINK,
                         MAX_SIZE_MULTIPLIER, MAX_TOTAL_SHIFT,
                         MOMENTUM_CAP, MOMENTUM_WEIGHT, SPREAD_SHRINK_CAP,
                         THIN_EDGE_MAX, THIN_EDGE_MIN_SIDE_PROB,
                         venue_haircut)

def clamp(x, lo=0.01, hi=0.99): return max(lo, min(hi, x))

def estimate_fair(m: Market):
    """Stages 1-2: price heuristic + venue calibration haircut.

    Starts from market implied probability (markets are usually well
    calibrated) and applies small, capped adjustments from
    agent/parameters.py: damped momentum, favourite-longshot
    shrinkage, wide-spread shrinkage, and the measured venue
    favourite-band haircut. Every adjustment is logged.
    """
    p = clamp(m.yes_price)
    reasons = [f"implied={p:.3f}"]
    mom = max(-MOMENTUM_CAP, min(MOMENTUM_CAP,
                                 MOMENTUM_WEIGHT * m.price_change_24h))
    if abs(mom) > 0.001:
        reasons.append(f"momentum_adj={mom:+.3f} (24h change {m.price_change_24h:+.3f}, damped x{MOMENTUM_WEIGHT}, capped {MOMENTUM_CAP})")
    shrink = LONGSHOT_SHRINK * (0.5 - p)
    reasons.append(f"longshot_shrink={shrink:+.3f}")
    spread_pen = 0.0
    if m.spread is not None and m.spread > 0.05:
        spread_pen = max(-SPREAD_SHRINK_CAP,
                         min(SPREAD_SHRINK_CAP, -(m.spread - 0.05) * (p - 0.5)))
        reasons.append(f"wide_spread={m.spread:.3f} shrink_adj={spread_pen:+.3f}")
    haircut = venue_haircut(m.venue, p)
    if haircut:
        reasons.append(f"venue_haircut={haircut:+.3f} ({m.venue} favourite-band calibration, parameters.py)")
    fair = clamp(p + mom + shrink + spread_pen + haircut)
    reasons.append(f"fair={fair:.3f}")
    return fair, reasons

def kelly(p_win: float, price: float) -> float:
    """Kelly fraction for buying a binary contract at `price` paying 1."""
    if price <= 0 or price >= 1: return 0.0
    b = (1.0 - price) / price
    f = (p_win * b - (1.0 - p_win)) / b
    return max(0.0, f)

def decide(m: Market, bankroll=1000.0, min_edge=0.01, kelly_cap=None,
           max_stake_pct=0.02, min_liquidity=1000.0, max_spread=0.10,
           min_probability=0.0, max_probability=1.0,
           fundamentals=None, orientation=1, crowd=None,
           phase="none", surprise_sign=0, news_decision=None,
           active_mode=True) -> Decision:
    """Run one market through the pipeline stages above.

    fundamentals: optional FundamentalModifier (insider/macro/politics;
    when a news_decision is supplied the caller strips news_events
    from the modifier so the news shift is counted once, here).
    orientation: +1 YES=risk-on, -1 YES=risk-off, 0 unknown (blackout
    and size cuts only, never a shift). news_decision: optional
    NewsDecision from agent.fundamentals.decide_news; supersedes the
    legacy crowd/phase contrarian assessment.
    """
    if orientation not in (-1, 0, 1):
        raise ValueError("orientation must be -1, 0 or 1")
    fair, reasons = estimate_fair(m)
    codes = []
    if venue_haircut(m.venue, clamp(m.yes_price)):
        codes.append("VENUE_HAIRCUT")
    size_multiplier = 1.0
    total_shift = 0.0
    confirmed_side = None      # side a confirmed candidate points to
    strong_confirmed = False   # cross-confirmed: aggressive sizing

    def apply_shift(shift, label):
        """Apply a non-price shift inside the 8pp total cap."""
        nonlocal fair, total_shift
        allowed = max(-MAX_TOTAL_SHIFT, min(MAX_TOTAL_SHIFT,
                                            total_shift + shift)) - total_shift
        if allowed != shift:
            codes.append("TOTAL_SHIFT_CAPPED")
            reasons.append(f"{label} capped: {shift:+.3f} -> {allowed:+.3f} "
                           f"(total non-price shift cap {MAX_TOTAL_SHIFT})")
        total_shift += allowed
        fair = clamp(fair + allowed)
        reasons.append(f"{label}={allowed:+.3f} fair={fair:.3f}")
        return allowed

    # Stage 4: fundamental modifier.
    if fundamentals is not None:
        reasons += fundamentals.reasons
        if orientation and fundamentals.prob_shift:
            apply_shift(fundamentals.prob_shift * orientation,
                        "fundamental_shift")
            codes.append("FUNDAMENTAL_SHIFT")
        size_multiplier = fundamentals.size_multiplier
        if fundamentals.blackout:
            codes.append("FUNDAMENTAL_BLACKOUT")

    # Stages 3+5+6: crowding, news state, contrarian.
    guard_skip = None
    if news_decision is not None:
        reasons += news_decision.reasons
        codes += news_decision.reason_codes
        if news_decision.prob_shift_yes:
            apply_shift(news_decision.prob_shift_yes, "news_shift")
        size_multiplier *= news_decision.size_multiplier
        if news_decision.skip:
            guard_skip = (f"skip: news decision {news_decision.state}/SKIP "
                          f"[{','.join(news_decision.reason_codes)}]")
        elif news_decision.action == "CONTRARIAN_CANDIDATE" \
                and news_decision.candidate_side:
            confirmed_side = news_decision.candidate_side
            strong_confirmed = bool(news_decision.confirmations)
        elif news_decision.action == "FOLLOW_SMALL" \
                and news_decision.crowding_side:
            confirmed_side = news_decision.crowding_side
            strong_confirmed = bool(news_decision.confirmations)
    elif crowd is not None and fundamentals is not None and orientation:
        from .fundamentals import crowding_signal, assess_contrarian
        crowding = crowding_signal(m.yes_price, m.price_change_24h, crowd)
        assess = assess_contrarian(
            crowding, fundamentals.score * orientation,
            phase=phase, surprise_sign=surprise_sign * orientation)
        reasons += assess.reasons
        if assess.candidate_side:
            codes.append("CONTRARIAN_CANDIDATE")
            confirmed_side = assess.candidate_side
            # Contrarian flag already required fundamental divergence;
            # aligned fundamental score makes it strong-confirmed.
            strong_confirmed = abs(fundamentals.score) >= 0.3
        if assess.prob_shift_yes:
            apply_shift(assess.prob_shift_yes, "contrarian_shift")
        size_multiplier *= assess.size_multiplier
        if assess.skip:
            guard_skip = ("skip: contrarian guard (fact surprise against "
                          "the crowd, price discovery in progress)")
            codes.append("SURPRISE_AGAINST_CROWD")
    size_multiplier = max(0.0, min(MAX_SIZE_MULTIPLIER, size_multiplier))  # base cap; strong-confirmed boost applied at sizing

    # Stage 7: model probability vs price, both sides.
    yes_edge = fair - m.yes_price
    no_fair = 1.0 - fair
    no_edge = no_fair - (m.no_price if m.no_price is not None else 1-m.yes_price)
    if yes_edge >= no_edge:
        side, implied, fair_side, edge = "YES", m.yes_price, fair, yes_edge
    else:
        side, implied, fair_side, edge = "NO", (m.no_price or 1-m.yes_price), no_fair, no_edge
    if confirmed_side is None and fundamentals is not None and orientation \
            and abs(fundamentals.score) >= 0.3 \
            and (fundamentals.score * orientation > 0) == (side == "YES"):
        confirmed_side = side
        codes.append("FUNDAMENTAL_CONFIRMED")
    confirmed = bool(active_mode and confirmed_side == side
                     and not guard_skip)
    if confirmed:
        codes.append("CONFIRMED_CANDIDATE")
        if strong_confirmed:
            codes.append("STRONG_CONFIRMED")
    eff_min_edge = min(min_edge, CONFIRMED_MIN_EDGE) if confirmed else min_edge
    reasons.append(f"side={side} edge={edge:+.3f} min_edge={eff_min_edge}"
                   + (" (confirmed thin-edge gate)" if confirmed
                      and eff_min_edge < min_edge else ""))
    if 0 < implied < 1:
        ev = fair_side * (1.0 / implied - 1.0) - (1.0 - fair_side)
        reasons.append(f"ev_per_unit={ev:+.4f} (fair {fair_side:.3f} vs price {implied:.3f})")

    # Stages 8-9: guards, then sizing.
    action, stake, kf = "SKIP", 0.0, 0.0
    if guard_skip:
        reasons.append(guard_skip)
    elif fundamentals is not None and fundamentals.blackout:
        reasons.append("skip: fundamental blackout (high-impact news or "
                       "unresolved severe political event)")
    elif not (min_probability <= implied <= max_probability):
        codes.append("OUTSIDE_PROBABILITY_BAND")
        reasons.append(f"skip: implied {implied:.3f} outside probability band "
                       f"[{min_probability:.2f}, {max_probability:.2f}]")
    elif m.liquidity < min_liquidity:
        codes.append("LOW_LIQUIDITY")
        reasons.append(f"skip: liquidity {m.liquidity:.0f} < {min_liquidity:.0f}")
    elif m.spread is not None and m.spread > max_spread:
        codes.append("SPREAD_TOO_WIDE")
        reasons.append(f"skip: spread {m.spread:.3f} > {max_spread}")
    elif m.spread is not None and 0 < implied < 1 and \
            m.spread > 0.25 * min(implied, 1.0 - implied):
        # Relative-spread guard: an absolute 0.10 spread cap is lax on a
        # 0.95 favourite (the whole upside is 0.05). If crossing the
        # spread costs more than a quarter of the smaller side's value,
        # the quoted price is not trustworthy enough to size on.
        codes.append("RELATIVE_SPREAD_TOO_WIDE")
        reasons.append(f"skip: spread {m.spread:.3f} > 25% of smaller side "
                       f"{min(implied, 1.0 - implied):.3f} (thin book)")
    elif edge < THIN_EDGE_MAX and implied < THIN_EDGE_MIN_SIDE_PROB:
        codes.append("THIN_EDGE_LONGSHOT")
        reasons.append(f"skip: thin edge {edge:+.3f} on deep longshot "
                       f"implied {implied:.3f} < {THIN_EDGE_MIN_SIDE_PROB} "
                       "(haircut lottery, not information)")
    elif edge < eff_min_edge:
        codes.append("EDGE_BELOW_THRESHOLD")
        reasons.append("skip: edge below threshold (no proven mispricing)")
    else:
        eff_max_stake_pct = max_stake_pct
        eff_size_multiplier = size_multiplier
        shrink = KELLY_EDGE_SHRINK
        if confirmed and strong_confirmed:
            eff_max_stake_pct = max(max_stake_pct, CONFIRMED_MAX_STAKE_PCT)
            eff_size_multiplier = min(CONFIRMED_SIZE_CAP,
                                      size_multiplier * CONFIRMED_SIZE_CAP)
            shrink = CONFIRMED_KELLY_EDGE_SHRINK
            codes.append("AGGRESSIVE_CONFIRMED_SIZING")
        eff_kelly_cap = 2.0 * eff_max_stake_pct if kelly_cap is None else kelly_cap
        # Kelly on a half-shrunk edge: Wilson lower-bound Kelly was
        # zero in every backtest bucket, so the point edge is halved
        # before sizing (parameters.KELLY_EDGE_SHRINK).
        p_kelly = implied + shrink * edge
        raw_kf = kelly(p_kelly, implied)
        kf = min(raw_kf, eff_kelly_cap)
        stake = round(min(bankroll * kf * KELLY_FRACTION,
                          bankroll * eff_max_stake_pct)
                      * eff_size_multiplier, 2)
        if stake <= 0:
            codes.append("KELLY_STAKE_ZERO")
            reasons.append("skip: Kelly stake zero")
        else:
            action = "PAPER_BUY"
            codes.append("PAPER_BUY")
            binds = "per-market cap" if raw_kf > eff_kelly_cap else "half-Kelly"
            reasons.append(f"half-Kelly capped stake={stake} "
                           f"(size x{eff_size_multiplier:.2f}, kelly={kf:.3f} on "
                           f"{shrink:.0%}-shrunk edge, kelly_cap={eff_kelly_cap:.3f}, "
                           f"cap {eff_max_stake_pct:.0%} bankroll, binding={binds})")
    if action == "SKIP" and "SKIP" not in codes:
        codes.append("SKIP")
    return Decision(m.venue, m.market_id, m.question, side, round(implied,4),
                    round(fair_side,4), round(edge,4), round(kf,4), stake, action, reasons,
                    group=m.group, reason_codes=codes,
                    news_decision=(news_decision.to_log_dict()
                                   if news_decision is not None else None))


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

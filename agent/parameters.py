"""Central decision parameters, recalculated from the backtests.

Every number the decision pipeline uses lives here with its source.
The rule (26 Dec 2026 restructure): no inherited magic numbers. A
parameter is either (a) measured in a backtest in this repo, (b) a
hard risk cap chosen conservative and labelled as judgement, or
(c) removed. docs/ARCHITECTURE.md carries the old-vs-new table.

Calibration evidence (88-98% favourite band, main band set
26 Dec 2026; gap = realised minus expected win rate;
BACKTEST-BAND-88-98.md, pooled across deduped cached rows):

- Polymarket: pooled gap -1.31pp (n=176, z=-0.85) with a sign flip
  across regimes: 2026 -11.05pp (n=55, z=-3.66), 2024 +4.31pp
  (n=39), 2025 +3.06pp (n=42), earliest +2.02pp (n=40). Haircut is
  the pooled gap shrunk by half for the sign flip: -0.65pp, rounded
  -0.7pp. (Old 79-97% band: pooled -2.9pp, haircut -1.5pp.)
- Kalshi: pooled +0.19pp (n=122), 2026 +0.72pp (n=89), earliest
  -1.26pp (n=33), sign flip, inside noise either way: haircut 0.
- Opinion Labs: pooled +2.32pp (n=43 deduped; 2026 band n=4 too
  small to read). Not credible at this n; haircut capped +0.5pp.
- predict.fun: +2.69pp (n=163, z=+1.65) but most band points are
  correlated No-side neg-risk submarkets, so effective n is far
  smaller and z is optimistic. Haircut +0.9pp (about a third of the
  measured gap).

Haircuts apply only inside the 88-98% band they were measured in,
to the favourite side. Outside the band there is no measurement, so
there is no adjustment.
"""

# --- price heuristic (strategy.estimate_fair) -----------------------
# Momentum: following the crowd roughly broke even before costs and
# lost after them in every contrarian-backtest period, so trend
# continuation earns only a token weight. Was x0.25 capped 3pp.
MOMENTUM_WEIGHT = 0.10
MOMENTUM_CAP = 0.01
# Favourite-longshot shrinkage toward 0.5. Was 0.04 (-1.6pp at
# p=0.90); halved to 0.02 in the restructure because the venue
# haircut now carries the measured part of the same favourite
# overpricing — keeping both at full strength double-counted one
# calibration gap and manufactured longshot trades (variant
# backtest, BACKTEST-PIPELINE.md).
LONGSHOT_SHRINK = 0.02
# Wide-spread shrinkage cap (judgement cap, unchanged).
SPREAD_SHRINK_CAP = 0.02

# --- venue calibration haircuts (favourite side, band only) ---------
BAND_LO, BAND_HI = 0.88, 0.98
VENUE_HAIRCUTS = {
    "polymarket": -0.007,
    "kalshi": 0.0,
    "opinion": 0.005,
    "opinionlabs": 0.005,
    "predict.fun": 0.009,
    "predictfun": 0.009,
}
# Source stats behind the haircuts, for audit and docs generation.
VENUE_CALIBRATION = {
    "polymarket": {"pooled_gap_pp": -1.31, "n": 176, "sign_flip": True,
                   "latest_gap_pp": -11.05, "latest_n": 55,
                   "latest_z": -3.66},
    "kalshi": {"pooled_gap_pp": 0.19, "n": 122, "sign_flip": True,
               "latest_gap_pp": 0.72, "latest_n": 89, "latest_z": 0.31},
    "opinion": {"pooled_gap_pp": 2.32, "n": 43, "sign_flip": False,
                "latest_gap_pp": 7.90, "latest_n": 4, "latest_z": 0.59},
    "predict.fun": {"pooled_gap_pp": 2.69, "n": 163, "sign_flip": False,
                    "latest_gap_pp": 2.69, "latest_n": 163,
                    "latest_z": 1.65},
}


def venue_haircut(venue, yes_price):
    """Probability adjustment to YES fair from venue calibration.

    Nonzero only when the favourite side sits in the measured
    88-98% band. Sign: a negative haircut means favourites were
    overpriced, so YES fair falls when YES is the favourite and
    rises when NO is.
    """
    favourite = max(yes_price, 1.0 - yes_price)
    if not (BAND_LO <= favourite <= BAND_HI):
        return 0.0
    haircut = VENUE_HAIRCUTS.get(str(venue).strip().lower(), 0.0)
    return haircut if yes_price >= 0.5 else -haircut


# --- edge and sizing -------------------------------------------------
# Active gate (26 Dec 2026, second upgrade): the 3pp gate produced
# 3 trades from 1,034 cached markets — too passive to evaluate or
# train on. Gate grid on the same caches/costs (agent-decision mode,
# $10k compounding per period, BACKTEST-PIPELINE.md): 2pp = 63 trades
# but all deep-longshot fades (avg implied ~0.08, win 11%, worst
# period -10.2% hitting the drawdown stop); 1.5pp similar. The
# loosened gate therefore pairs 1pp with a thin-edge side floor:
# below 3pp edge, sides priced under 0.15 are lottery tickets whose
# "edge" is mostly the venue haircut, not information. 1pp + floor
# = 50 trades, win 18%, aggregate -$364 over 8x$10k periods, worst
# period -3.5% — near breakeven after costs, drawdown controlled,
# enough decisions to audit. That is the chosen trade-off, not an
# edge claim: loosening further (0.5pp) or dropping the floor
# re-enters longshot bleed (worst period -10%+).
DEFAULT_MIN_EDGE = 0.01
# Confirmed candidates (contrarian/news/fundamental aligned, reason
# codes complete) may enter on thinner edge; unconfirmed price-only
# candidates keep DEFAULT_MIN_EDGE. Conflict/blackout still SKIP.
CONFIRMED_MIN_EDGE = 0.005
THIN_EDGE_MAX = 0.03
THIN_EDGE_MIN_SIDE_PROB = 0.15
# Kelly input shrinks the claimed edge by half before sizing: Wilson
# lower-bound Kelly was 0.000 in every backtest bucket, i.e. the
# point-estimate edge is not trustworthy at face value. Half-Kelly on
# a half-shrunk edge is the paper compromise; caps still bind.
KELLY_EDGE_SHRINK = 0.5
KELLY_FRACTION = 0.5            # half-Kelly (race mode: quarter)
# An unproven modifier may cut size, never raise it above base.
# Was 1.25; backtests prove no edge to lever. See fundamentals.py.
MAX_SIZE_MULTIPLIER = 1.0
# Aggressive sizing is reserved for strong confirmed candidates
# (contrarian/news candidate with cross-confirmation, or contrarian
# candidate plus aligned fundamentals): size multiplier may reach
# 1.25 and the per-position cap rises 2% -> 3% of bankroll. Total
# exposure cap 15%, correlation-group cap unchanged at 4%, daily
# loss cap unchanged, no drawdown stop / profit target. Aggression follows
# confirmation, never replaces it.
CONFIRMED_SIZE_CAP = 1.25
CONFIRMED_MAX_STAKE_PCT = 0.03
CONFIRMED_KELLY_EDGE_SHRINK = 0.75
MAX_TOTAL_EXPOSURE_PCT = 0.15
# No drawdown stop and no per-trade profit target (user-set
# 26 Dec 2026, reverting the same-day -10% stop / +5% target):
# nothing halts on peak-to-trough loss and no winner is capped.
# What still binds: per-position cap, correlation-group cap 4%,
# total exposure cap, and the pipeline daily-loss cap (5% of
# bankroll committed+realised per day, config.RiskLimits) — a
# daily entry budget, not a drawdown halt. Risk, stated plainly:
# without a drawdown stop a bad regime can bleed the full
# bankroll; backtest max drawdown is reported observed, never
# truncated by a stop.

# --- fundamental / contrarian / news caps (judgement caps) ----------
# Shift caps are ceilings, not expected shifts: typical combined
# scores land at 1-2pp. 5pp is roughly the largest band-gap SE, so a
# full-cap shift is already a strong claim; contrarian extra 3pp
# because raw fading lost heavily in the backtest.
MAX_FUNDAMENTAL_SHIFT = 0.05
MAX_CONTRARIAN_SHIFT = 0.03
MAX_TOTAL_SHIFT = MAX_FUNDAMENTAL_SHIFT + MAX_CONTRARIAN_SHIFT

# --- risk profiles (user-set 26 Dec 2026: aggressive is default) ---
# Aggressive is the shipped default for pipeline and race mode:
# gate 1pp, confirmed candidates 0.5pp, strong-confirmed cap 3%,
# total exposure 15%, no drawdown stop, no profit target
# (buy-the-rumour/sell-the-fact logic restored, user-set 26 Dec).
# Honest risk from BACKTEST-4PLATFORM.md: with the old -10% stop
# the aggressive run halted on Polymarket at -10.65% (0% win rate
# on 14 trades) while moderate lost -1.37% and conservative
# -0.62%; without a stop that bleed is no longer truncated.
# Aggression scales bleed as well as gains and is gated on
# cross-confirmation for sizing above the base cap. Moderate and
# conservative stay available as explicit options, never defaults.
DEFAULT_PROFILE = "aggressive"
PROFILES = {
    "aggressive": {
        "min_edge": DEFAULT_MIN_EDGE,
        "confirmed_min_edge": CONFIRMED_MIN_EDGE,
        "max_stake_pct": 0.02,
        "confirmed_max_stake_pct": CONFIRMED_MAX_STAKE_PCT,
        "max_total_exposure_pct": MAX_TOTAL_EXPOSURE_PCT,
        "kelly_fraction": KELLY_FRACTION,
        "kelly_edge_shrink": CONFIRMED_KELLY_EDGE_SHRINK,
    },
    "moderate": {
        "min_edge": DEFAULT_MIN_EDGE,
        "confirmed_min_edge": CONFIRMED_MIN_EDGE,
        "max_stake_pct": 0.02,
        "confirmed_max_stake_pct": 0.02,
        "max_total_exposure_pct": 0.10,
        "kelly_fraction": 0.5,
        "kelly_edge_shrink": KELLY_EDGE_SHRINK,
    },
    "conservative": {
        "min_edge": DEFAULT_MIN_EDGE,
        "confirmed_min_edge": CONFIRMED_MIN_EDGE,
        "max_stake_pct": 0.01,
        "confirmed_max_stake_pct": 0.01,
        "max_total_exposure_pct": 0.05,
        "kelly_fraction": 0.25,
        "kelly_edge_shrink": KELLY_EDGE_SHRINK,
    },
}

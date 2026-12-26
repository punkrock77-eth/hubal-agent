"""Central decision parameters, recalculated from the backtests.

Every number the decision pipeline uses lives here with its source.
The rule (26 Dec 2026 restructure): no inherited magic numbers. A
parameter is either (a) measured in a backtest in this repo, (b) a
hard risk cap chosen conservative and labelled as judgement, or
(c) removed. docs/ARCHITECTURE.md carries the old-vs-new table.

Calibration evidence (79-97% favourite band, gap = realised minus
expected win rate; BACKTEST-2026.md, BACKTEST-REAL.md,
BACKTEST-CONTRARIAN.md):

- Polymarket: 2026 gap -15.44pp (n=51, z=-3.67) but 2024 +7.16pp
  (n=27), 2025 +7.75pp (n=15), earliest +2.71pp (n=37). Pooled
  n-weighted gap -2.9pp with a sign flip across regimes: favourites
  were overpriced in the latest sample, cheap before. Haircut is the
  pooled gap shrunk by half for the sign flip, capped at 3pp: -1.5pp.
- Kalshi: 2026 -0.23pp (n=111), earliest +1.03pp (n=73), and the gap
  flipped sign between two samples a day apart. Pooled +0.3pp, inside
  noise either way: haircut 0. A venue whose gap will not sit still
  earns no adjustment.
- Opinion Labs: 2026 +14.86pp on n=17 at 100% realised (small-sample
  artefact), earliest +3.17pp (n=34). Pooled +7.1pp is not credible
  at this n; haircut capped at +0.5pp until the sample grows.
- predict.fun: +2.84pp (n=187, z=+1.63) but most band points are
  correlated No-side neg-risk submarkets, so effective n is far
  smaller and z is optimistic. Haircut +1.0pp (about a third of the
  measured gap).

Haircuts apply only inside the 79-97% band they were measured in,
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
BAND_LO, BAND_HI = 0.79, 0.97
VENUE_HAIRCUTS = {
    "polymarket": -0.015,
    "kalshi": 0.0,
    "opinion": 0.005,
    "opinionlabs": 0.005,
    "predict.fun": 0.010,
    "predictfun": 0.010,
}
# Source stats behind the haircuts, for audit and docs generation.
VENUE_CALIBRATION = {
    "polymarket": {"pooled_gap_pp": -2.9, "n": 130, "sign_flip": True,
                   "latest_gap_pp": -15.44, "latest_n": 51,
                   "latest_z": -3.67},
    "kalshi": {"pooled_gap_pp": 0.3, "n": 184, "sign_flip": True,
               "latest_gap_pp": -0.23, "latest_n": 111, "latest_z": -0.08},
    "opinion": {"pooled_gap_pp": 7.1, "n": 51, "sign_flip": False,
                "latest_gap_pp": 14.86, "latest_n": 17, "latest_z": 1.72},
    "predict.fun": {"pooled_gap_pp": 2.84, "n": 187, "sign_flip": False,
                    "latest_gap_pp": 2.84, "latest_n": 187,
                    "latest_z": 1.63},
}


def venue_haircut(venue, yes_price):
    """Probability adjustment to YES fair from venue calibration.

    Nonzero only when the favourite side sits in the measured
    79-97% band. Sign: a negative haircut means favourites were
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
# loss and drawdown stops unchanged. Aggression follows
# confirmation, never replaces it.
CONFIRMED_SIZE_CAP = 1.25
CONFIRMED_MAX_STAKE_PCT = 0.03
CONFIRMED_KELLY_EDGE_SHRINK = 0.75
MAX_TOTAL_EXPOSURE_PCT = 0.15
# Drawdown stop (user-set 26 Dec 2026): halt new entries / flatten at
# -5% from peak equity, tightened from the -10% backtest stop. One
# default everywhere: pipeline RiskLimits, race mode, backtests.
# Note race mode previously defaulted to -2%; the unified -5% is the
# user's explicit setting, and race sizing caps (1% position, 5%
# total) still bind first in most paths.
DRAWDOWN_STOP_PCT = 0.05

# --- fundamental / contrarian / news caps (judgement caps) ----------
# Shift caps are ceilings, not expected shifts: typical combined
# scores land at 1-2pp. 5pp is roughly the largest band-gap SE, so a
# full-cap shift is already a strong claim; contrarian extra 3pp
# because raw fading lost heavily in the backtest.
MAX_FUNDAMENTAL_SHIFT = 0.05
MAX_CONTRARIAN_SHIFT = 0.03
MAX_TOTAL_SHIFT = MAX_FUNDAMENTAL_SHIFT + MAX_CONTRARIAN_SHIFT

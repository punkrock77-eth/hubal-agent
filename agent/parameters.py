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
# Cost drag in the backtests: slippage +0.005 on entry plus 1% fee is
# roughly 1.5pp of edge at favourite prices. min_edge 3pp = twice the
# drag, so a trade must clear costs with room for calibration noise
# (band gap SEs were 1.7-4.2pp). Kept at 0.03, now justified.
DEFAULT_MIN_EDGE = 0.03
# Kelly input shrinks the claimed edge by half before sizing: Wilson
# lower-bound Kelly was 0.000 in every backtest bucket, i.e. the
# point-estimate edge is not trustworthy at face value. Half-Kelly on
# a half-shrunk edge is the paper compromise; caps still bind.
KELLY_EDGE_SHRINK = 0.5
KELLY_FRACTION = 0.5            # half-Kelly (race mode: quarter)
# An unproven modifier may cut size, never raise it above base.
# Was 1.25; backtests prove no edge to lever. See fundamentals.py.
MAX_SIZE_MULTIPLIER = 1.0

# --- fundamental / contrarian / news caps (judgement caps) ----------
# Shift caps are ceilings, not expected shifts: typical combined
# scores land at 1-2pp. 5pp is roughly the largest band-gap SE, so a
# full-cap shift is already a strong claim; contrarian extra 3pp
# because raw fading lost heavily in the backtest.
MAX_FUNDAMENTAL_SHIFT = 0.05
MAX_CONTRARIAN_SHIFT = 0.03
MAX_TOTAL_SHIFT = MAX_FUNDAMENTAL_SHIFT + MAX_CONTRARIAN_SHIFT

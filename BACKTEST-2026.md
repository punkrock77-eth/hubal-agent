# 2026 backtest — markets closing in calendar 2026, 79–97% band

Paper only. No money, wallet, or orders. First run 24 Dec 2026; rerun
25 Dec 2026 from cleared caches (`backtest_2026.py` for Polymarket/Kalshi/
Opinion, `backtest_predict_fun.py` for predict.fun mainnet, read-only).
Polymarket reproduced exactly. Kalshi and Opinion did not, because their
sampling strides over a growing settled set: Kalshi band n moved 90 -> 111
and its gap flipped +4.80 pp (z +1.49) to -0.23 pp (z -0.08); Opinion usable
fell 98 -> 71, band n 33 -> 17, gap +2.61 pp (z +0.47) to +14.86 pp
(z +1.72, realised 100% on n=17). Day-to-day sample churn of this size is
itself the finding: none of these gaps is stable enough to trade on. Machine results:
`data/backtest_2026_results.json` and `data/backtest_predict_fun_results.json`.
Earliest-history sample: [BACKTEST-REAL.md](BACKTEST-REAL.md).

## Method (same for every venue)

- Entry snapshot: last public price at or before close − 24h. The 2026 run
  also requires that point to be fresh (no older than 72h before close);
  without that rule Polymarket history points can be months stale.
- Band: favourite-side probability `max(p, 1-p)` between 0.79 and 0.97.
  The favourite can be the Yes or the No side; this is not a Yes-only test.
- Calibration: expected win rate = mean market probability, realised =
  actual favourite win rate. EV per $1 staked before costs =
  `p_realised * (1/price - 1) - (1 - p_realised)` at the bucket mean price.
- Costs, stated up front and uniform: slippage +0.005 on the entry price,
  fee 1% of stake. These are assumptions, not each venue's exact fee schedule.
- Kelly in the bucket tables is computed from the Wilson 95% lower bound of
  the realised win rate, not the point estimate. An earlier version used the
  point estimate and printed Kelly 1.000 for buckets that went 5/5; that was
  an in-sample artefact and it is gone. Even the Wilson version is a
  diagnostic, not a sizing recommendation.
- Agent strategy: the shipped heuristic (edge ≥ 3 points, half-Kelly capped
  at 2% of a $1,000 paper bankroll), run unfiltered and band-filtered.

## Samples and their biases

| Venue | Sampling | Usable | Close range | Bias, stated plainly |
|---|---|---:|---|---|
| Polymarket | Per month of 2026, top-volume closed binary markets, up to 20 usable/month, volume ≥ $10k, duration ≥ 48h | 226 | 2026-01-01 to 2026-12-09 | Liquid-market bias: dominated by large geopolitical events. December contributes few usable markets because top-volume December markets were mostly unresolved or had no fresh snapshot. |
| Kalshi | KXHIGHNY series, stride-sampled across 2026 | 239 | 2026-01-01 to 2026-11-02 | One weather series; same-day strikes correlated. November–December candidates produced no usable historical-candle entries, so the sample stops in October. |
| Opinion Labs | Resolved binary pages stride-sampled, duration ≥ 48h | 71 | 2026-02-14 to 2026-05-02 | Concentrated Jan–May; later Opinion markets are mostly short-duration. Some same-title submarkets correlate. Future-dated backfill points are dropped. |
| predict.fun | DEFAULT variant, RESOLVED, sorted by total volume, first 15 pages, up to 20 usable/month, duration ≥ 48h | 240 | 2026-01-01 to 2026-12-20 | Liquid-market bias and correlated neg-risk submarkets (one category split into many strikes/teams). The API has no trading-close field; close is proxied by the `PRICE_PROPOSED` status-log timestamp. |
| predicted.gg | — | 0 | — | Prediction class closed (`not_licensed`), zero prediction events in the public feed, checked 24 Dec 2026. Nothing to backtest; n=0 is stated, not filled in. |

## Calibration in the 79–97% band

| Venue | Usable | n in band | Expected WR | Realised WR | Gap | SE | z | Flat $10 favourite PnL after costs | Brier (Yes side) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Polymarket | 226 | 51 | 89.95% | 74.51% | -15.44 pp | 4.21 pp | -3.67 | $-95.51 on $510 | 0.1881 |
| Kalshi | 239 | 111 | 89.42% | 89.19% | -0.23 pp | 2.92 pp | -0.08 | $-21.37 on $1,110 | 0.1269 |
| Opinion Labs | 71 | 17 | 85.14% | 100.00% | +14.86 pp | 8.63 pp | +1.72 | $+27.35 on $170 | 0.1900 |
| predict.fun | 240 | 187 | 93.95% | 96.79% | +2.84 pp | 1.74 pp | +1.63 | $+27.91 on $1,870 | 0.0653 |

| predicted.gg | 0 | 0 | — | — | — | — | — | — | — |

Reading, venue by venue:

- Polymarket top-volume 2026 favourites were overpriced in this sample:
  expected 89.95%, realised 74.51%
  (n=51, z=-3.67), reproduced exactly on rerun. That is a
  statement about this liquid, geopolitics-heavy sample, not about every
  Polymarket market.
- Kalshi flipped sign between the 24 and 25 Dec samples (see header):
  calibrated within noise either way, slightly cheap one day, flat the next.
- Opinion's rerun band is n=17 with realised 100% — a small-sample
  artefact of sample churn, z=+1.72, not an edge.
- predict.fun favourites were slightly cheap and within noise
  (z=+1.63), and most band points are No-side neg-risk submarkets
  that correlate, so the effective sample is smaller than n and the nominal
  z is optimistic.
- Against the earliest-history report, the lesson is that calibration in
  this band depends on venue and market type, and the samples themselves
  churn day to day. There is no consistent one-direction mispricing across
  venues, and no proven agent edge.

## Bucket tables

Polymarket (n in band = 51):

| Bucket | n | Expected | Realised | Gap pp | Implied odds | Fair odds (realised) | EV/$1 before costs | Wilson 95% lower WR | Kelly from Wilson lower |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 79%-82% | 5 | 79.90% | 60.00% | -19.90 | 1.252 | 1.667 | -0.2491 | 23.07% | 0.000 |
| 82%-85% | 6 | 83.53% | 50.00% | -33.53 | 1.197 | 2.000 | -0.4014 | 18.76% | 0.000 |
| 85%-88% | 5 | 86.28% | 100.00% | +13.72 | 1.159 | 1.000 | +0.1590 | 56.55% | 0.000 |
| 88%-91% | 10 | 89.70% | 70.00% | -19.70 | 1.115 | 1.429 | -0.2196 | 39.68% | 0.000 |
| 91%-94% | 8 | 92.13% | 87.50% | -4.63 | 1.085 | 1.143 | -0.0503 | 52.91% | 0.000 |
| 94%-97% | 17 | 95.36% | 76.47% | -18.89 | 1.049 | 1.308 | -0.1981 | 52.74% | 0.000 |

Kalshi (n in band = 111):

| Bucket | n | Expected | Realised | Gap pp | Implied odds | Fair odds (realised) | EV/$1 before costs | Wilson 95% lower WR | Kelly from Wilson lower |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 79%-82% | 16 | 80.22% | 68.75% | -11.47 | 1.247 | 1.455 | -0.1430 | 44.40% | 0.000 |
| 82%-85% | 12 | 83.33% | 91.67% | +8.33 | 1.200 | 1.091 | +0.1000 | 64.61% | 0.000 |
| 85%-88% | 19 | 86.55% | 89.47% | +2.92 | 1.155 | 1.118 | +0.0337 | 68.61% | 0.000 |
| 88%-91% | 11 | 89.27% | 90.91% | +1.64 | 1.120 | 1.100 | +0.0183 | 62.26% | 0.000 |
| 91%-94% | 23 | 93.04% | 100.00% | +6.96 | 1.075 | 1.000 | +0.0748 | 85.69% | 0.000 |
| 94%-97% | 32 | 95.75% | 90.62% | -5.13 | 1.044 | 1.103 | -0.0535 | 75.78% | 0.000 |

Opinion Labs (n in band = 17):

| Bucket | n | Expected | Realised | Gap pp | Implied odds | Fair odds (realised) | EV/$1 before costs | Wilson 95% lower WR | Kelly from Wilson lower |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 79%-82% | 3 | 79.30% | 100.00% | +20.70 | 1.261 | 1.000 | +0.2610 | 43.85% | 0.000 |
| 82%-85% | 5 | 82.34% | 100.00% | +17.66 | 1.214 | 1.000 | +0.2145 | 56.55% | 0.000 |
| 85%-88% | 5 | 85.88% | 100.00% | +14.12 | 1.164 | 1.000 | +0.1644 | 56.55% | 0.000 |
| 88%-91% | 2 | 90.00% | 100.00% | +10.00 | 1.111 | 1.000 | +0.1111 | 34.24% | 0.000 |
| 91%-94% | 0 | — | — | — | — | — | — | — | — |
| 94%-97% | 2 | 94.20% | 100.00% | +5.80 | 1.062 | 1.000 | +0.0616 | 34.24% | 0.000 |

predict.fun (n in band = 187):

| Bucket | n | Expected | Realised | Gap pp | Implied odds | Fair odds (realised) | EV/$1 before costs | Wilson 95% lower WR | Kelly from Wilson lower |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 79%-82% | 6 | 81.00% | 100.00% | +19.00 | 1.235 | 1.000 | +0.2346 | 60.97% | 0.000 |
| 82%-85% | 9 | 82.88% | 66.67% | -16.21 | 1.207 | 1.500 | -0.1956 | 35.42% | 0.000 |
| 85%-88% | 12 | 86.38% | 100.00% | +13.62 | 1.158 | 1.000 | +0.1577 | 75.75% | 0.000 |
| 88%-91% | 8 | 89.38% | 100.00% | +10.62 | 1.119 | 1.000 | +0.1189 | 67.56% | 0.000 |
| 91%-94% | 31 | 92.71% | 90.32% | -2.38 | 1.079 | 1.107 | -0.0257 | 75.10% | 0.000 |
| 94%-97% | 130 | 96.41% | 99.23% | +2.82 | 1.037 | 1.008 | +0.0292 | 95.77% | 0.000 |

## Agent strategy

| Venue | Mode | Trades | Win rate | PnL | Max drawdown |
|---|---|---:|---:|---:|---:|
| Polymarket | unfiltered | 2 | 50.00% | $+25.34 | 0.98% |
| Polymarket | band 79–97% | 0 | — | $+0.00 | 0.00% |
| Kalshi | unfiltered | 0 | — | $+0.00 | 0.00% |
| Kalshi | band 79–97% | 0 | — | $+0.00 | 0.00% |
| Opinion Labs | unfiltered | 0 | — | $+0.00 | 0.00% |
| Opinion Labs | band 79–97% | 0 | — | $+0.00 | 0.00% |
| predict.fun | unfiltered | 4 | 50.00% | $+84.15 | 3.60% |
| predict.fun | band 79–97% | 0 | — | $+0.00 | 0.00% |

Same pattern as the earliest-history run: zero band trades everywhere,
unfiltered trades mixed and few. The heuristic's edge remains unproven;
what is verified is market calibration per venue in 2026.

Rerun 26 Dec 2026 after the pipeline restructure (parameters.py):
band calibration above is byte-identical (it does not depend on agent
parameters); agent trades changed because momentum/shrinkage/haircut
parameters changed — Polymarket 6 trades $-30.75 -> 2 trades $+25.34,
Opinion 2 trades $-40.00 -> 0 trades. predict.fun agent row is from
the pre-restructure run (rows not retained, cannot rerun). Trade
counts this small prove nothing either way; see BACKTEST-PIPELINE.md
for the three-variant comparison.

## Limits

- Samples are not censuses; biases are listed above and they matter.
- Correlated submarkets/strikes shrink the effective sample below n.
- Uniform costs, one entry snapshot, bucket EV at mean price.
- predict.fun close times are proxied; entry is 24h before that proxy.

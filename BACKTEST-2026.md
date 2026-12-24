# 2026 backtest — markets closing in calendar 2026, 79–97% band

Paper only. No money, wallet, or orders. First run 24 Dec 2026, rerun the
same day from a cleared cache (`backtest_2026.py` for Polymarket/Kalshi/
Opinion, `backtest_predict_fun.py` for predict.fun mainnet with a free
developer-console API key, read-only). Machine results:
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
| Kalshi | KXHIGHNY series, stride-sampled across 2026 | 238 | 2026-01-01 to 2026-10-31 | One weather series; same-day strikes correlated. November–December candidates produced no usable historical-candle entries, so the sample stops in October. |
| Opinion Labs | Resolved binary pages stride-sampled, duration ≥ 48h | 98 | 2026-01-01 to 2026-05-02 | Concentrated Jan–May; later Opinion markets are mostly short-duration. Some same-title submarkets correlate. Future-dated backfill points are dropped. |
| predict.fun | DEFAULT variant, RESOLVED, sorted by total volume, first 15 pages, up to 20 usable/month, duration ≥ 48h | 240 | 2026-01-01 to 2026-12-20 | Liquid-market bias and correlated neg-risk submarkets (one category split into many strikes/teams). The API has no trading-close field; close is proxied by the `PRICE_PROPOSED` status-log timestamp. |
| predicted.gg | — | 0 | — | Prediction class closed (`not_licensed`), zero prediction events in the public feed, checked 24 Dec 2026. Nothing to backtest; n=0 is stated, not filled in. |

## Calibration in the 79–97% band

| Venue | Usable | n in band | Expected WR | Realised WR | Gap | SE | z | Flat $10 favourite PnL after costs | Brier (Yes side) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Polymarket | 226 | 51 | 89.95% | 74.51% | -15.44 pp | 4.21 pp | -3.67 | $-95.51 on $510 | 0.1881 |
| Kalshi | 238 | 90 | 89.64% | 94.44% | +4.80 pp | 3.21 pp | +1.49 | $+37.36 on $900 | 0.1444 |
| Opinion Labs | 98 | 33 | 88.30% | 90.91% | +2.61 pp | 5.60 pp | +0.47 | $+4.64 on $330 | 0.1867 |
| predict.fun | 240 | 187 | 93.95% | 96.79% | +2.84 pp | 1.74 pp | +1.63 | $+27.91 on $1,870 | 0.0653 |
| predicted.gg | 0 | 0 | — | — | — | — | — | — | — |

Reading, venue by venue:

- Polymarket top-volume 2026 favourites were overpriced in this sample:
  expected 89.95%, realised 74.51%
  (n=51, z=-3.67). That is a statement about this
  liquid, geopolitics-heavy sample, not about every Polymarket market.
- Kalshi and Opinion sit within noise of calibrated, slightly cheap.
- predict.fun favourites were slightly cheap and within noise
  (z=+1.63), and most band points are No-side neg-risk submarkets
  that correlate, so the effective sample is smaller than n and the nominal
  z is optimistic.
- Against the earliest-history report, the lesson is that calibration in
  this band depends on venue and market type. There is no consistent
  one-direction mispricing across venues, and no proven agent edge.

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

Kalshi (n in band = 90):

| Bucket | n | Expected | Realised | Gap pp | Implied odds | Fair odds (realised) | EV/$1 before costs | Wilson 95% lower WR | Kelly from Wilson lower |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 79%-82% | 9 | 80.33% | 100.00% | +19.67 | 1.245 | 1.000 | +0.2448 | 70.08% | 0.000 |
| 82%-85% | 9 | 84.00% | 100.00% | +16.00 | 1.190 | 1.000 | +0.1905 | 70.08% | 0.000 |
| 85%-88% | 19 | 86.76% | 89.47% | +2.71 | 1.153 | 1.118 | +0.0312 | 68.61% | 0.000 |
| 88%-91% | 12 | 89.37% | 83.33% | -6.04 | 1.119 | 1.200 | -0.0676 | 55.20% | 0.000 |
| 91%-94% | 18 | 92.36% | 100.00% | +7.64 | 1.083 | 1.000 | +0.0827 | 82.41% | 0.000 |
| 94%-97% | 24 | 95.81% | 95.83% | +0.02 | 1.044 | 1.043 | +0.0002 | 79.76% | 0.000 |

Opinion Labs (n in band = 33):

| Bucket | n | Expected | Realised | Gap pp | Implied odds | Fair odds (realised) | EV/$1 before costs | Wilson 95% lower WR | Kelly from Wilson lower |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 79%-82% | 6 | 80.25% | 100.00% | +19.75 | 1.246 | 1.000 | +0.2461 | 60.97% | 0.000 |
| 82%-85% | 9 | 83.50% | 66.67% | -16.83 | 1.198 | 1.500 | -0.2016 | 35.42% | 0.000 |
| 85%-88% | 0 | — | — | — | — | — | — | — | — |
| 88%-91% | 0 | — | — | — | — | — | — | — | — |
| 91%-94% | 9 | 92.23% | 100.00% | +7.77 | 1.084 | 1.000 | +0.0842 | 70.08% | 0.000 |
| 94%-97% | 9 | 94.53% | 100.00% | +5.47 | 1.058 | 1.000 | +0.0578 | 70.08% | 0.000 |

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
| Polymarket | unfiltered | 6 | 16.67% | $-30.75 | 9.65% |
| Polymarket | band 79–97% | 0 | — | $+0.00 | 0.00% |
| Kalshi | unfiltered | 0 | — | $+0.00 | 0.00% |
| Kalshi | band 79–97% | 0 | — | $+0.00 | 0.00% |
| Opinion Labs | unfiltered | 6 | 50.00% | $+31.87 | 5.94% |
| Opinion Labs | band 79–97% | 0 | — | $+0.00 | 0.00% |
| predict.fun | unfiltered | 4 | 50.00% | $+84.15 | 3.60% |
| predict.fun | band 79–97% | 0 | — | $+0.00 | 0.00% |

Same pattern as the earliest-history run: zero band trades everywhere,
unfiltered trades mixed and few. The heuristic's edge remains unproven;
what is verified is market calibration per venue in 2026.

## Limits

- Samples are not censuses; biases are listed above and they matter.
- Correlated submarkets/strikes shrink the effective sample below n.
- Uniform costs, one entry snapshot, bucket EV at mean price.
- predict.fun close times are proxied; entry is 24h before that proxy.

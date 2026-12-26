# Real-data backtest — earliest retrievable history, 79–97% band

Paper only. No money, wallet, or orders. First run 24 Dec 2026; rerun
25 Dec 2026 from a cleared cache with `real_backtest.py`. Polymarket and
Kalshi reproduced the 24 Dec numbers exactly. Opinion Labs did not: usable
markets fell 96 -> 92 and band n 35 -> 34 (one band market that resolved
against the favourite dropped out of the public sample), moving its gap
from +0.78 pp (z +0.16) to +3.17 pp (z +0.64) — still within noise, and a
reminder that these public samples are not frozen. Raw rows are cached in
`data/real_cache.json`, machine results in `data/real_backtest_results.json`.
The 2026 sample is a separate report: [BACKTEST-2026.md](BACKTEST-2026.md).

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

## Where the data starts, and what is missing

| Venue | Source | Usable sample | Honest notes |
|---|---|---:|---|
| Polymarket | Gamma API + data-api v2 `prices-history` | 64 | Entry prices start 2023-01-03, closes 2023-01-04 to 2023-12-31. Markets from 2020–2022 exist in Gamma but their price history is empty in data-api v2 (AMM era), so there is nothing honest to backtest before 2023. Binary Yes/No, volume ≥ $10k, duration ≥ 48h, 600 markets scanned. |
| Kalshi | historical markets + candlesticks | 242 | Closes 2021-08-07 to 2022-02-02, one series: KXHIGHNY (NYC daily high temperature), paginated to the end of 9,862 settled markets; oldest is `HIGHNY-21AUG06-T86`. Same-day strikes are correlated, so the effective sample is smaller than 242. |
| Opinion Labs | `openapi.opinion.trade/openapi` | 92 | Launch era, markets created from Oct 2025, closes 2025-10-31 to 2026-12-31 (some long-dated). Public endpoint answered without an API key. Hourly price history is only valid with `start_at`/`end_at`; without them the API returns a flat backfill. |
| predict.fun | `api.predict.fun` mainnet | 0 in this report | Mainnet history needs a free developer-console API key. A key was connected on 24 Dec 2026 and the 2026 sample is in [BACKTEST-2026.md](BACKTEST-2026.md); an earliest-history sample for this venue has not been run, so no number is claimed here. Testnet prices are not real-money history. |
| predicted.gg | public feed / status / leaderboard | 0 | Checked 24 Dec 2026: the prediction class is closed (`not_licensed`), prediction feeds have `intake_open: false`, and the public prediction feed contains zero events. There is no binary price-plus-resolution history to backtest. n=0 is a data fact, not a result. (predict.gg is a domain for sale, not a venue.) |

## Calibration in the 79–97% band

| Venue | Usable | n in band | Expected WR | Realised WR | Gap | SE | z | Flat $10 favourite PnL after costs | Brier (Yes side) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Polymarket | 64 | 37 | 94.59% | 97.30% | +2.71 pp | 3.72 pp | +0.73 | $+5.40 on $370 | 0.0831 |
| Kalshi | 242 | 73 | 86.64% | 87.67% | +1.03 pp | 3.98 pp | +0.26 | $-1.75 on $730 | 0.1985 |
| Opinion Labs | 92 | 34 | 90.94% | 94.12% | +3.17 pp | 4.92 pp | +0.64 | $+6.75 on $340 | 0.1150 |

| predict.fun | 0 in this report | 0 | — | — | — | — | — | — | — |
| predicted.gg | 0 | 0 | — | — | — | — | — | — | — |

Reading: in all three venues with data, the market price in this band already
equals the realised win rate within noise (|z| < 1). Gaps of +1.0 to +3.2
points on samples this size prove nothing. After the stated costs,
flat-betting favourites was roughly zero to slightly negative, except the
small Polymarket and Opinion samples.

## Bucket tables

Polymarket (n in band = 37):

| Bucket | n | Expected | Realised | Gap pp | Implied odds | Fair odds (realised) | EV/$1 before costs | Wilson 95% lower WR | Kelly from Wilson lower |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 79%-82% | 1 | 81.00% | 100.00% | +19.00 | 1.235 | 1.000 | +0.2346 | 20.65% | 0.000 |
| 82%-85% | 0 | — | — | — | — | — | — | — | — |
| 85%-88% | 1 | 87.65% | 100.00% | +12.35 | 1.141 | 1.000 | +0.1409 | 20.65% | 0.000 |
| 88%-91% | 2 | 90.00% | 100.00% | +10.00 | 1.111 | 1.000 | +0.1111 | 34.24% | 0.000 |
| 91%-94% | 9 | 92.44% | 88.89% | -3.56 | 1.082 | 1.125 | -0.0385 | 56.50% | 0.000 |
| 94%-97% | 28 | 96.25% | 96.43% | +0.18 | 1.039 | 1.037 | +0.0019 | 82.29% | 0.000 |

Kalshi (n in band = 73):

| Bucket | n | Expected | Realised | Gap pp | Implied odds | Fair odds (realised) | EV/$1 before costs | Wilson 95% lower WR | Kelly from Wilson lower |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 79%-82% | 19 | 80.32% | 84.21% | +3.89 | 1.245 | 1.188 | +0.0485 | 62.43% | 0.000 |
| 82%-85% | 10 | 83.80% | 80.00% | -3.80 | 1.193 | 1.250 | -0.0453 | 49.02% | 0.000 |
| 85%-88% | 13 | 85.69% | 92.31% | +6.62 | 1.167 | 1.083 | +0.0772 | 66.69% | 0.000 |
| 88%-91% | 13 | 89.27% | 84.62% | -4.65 | 1.120 | 1.182 | -0.0521 | 57.76% | 0.000 |
| 91%-94% | 9 | 91.78% | 88.89% | -2.89 | 1.090 | 1.125 | -0.0315 | 56.50% | 0.000 |
| 94%-97% | 9 | 95.56% | 100.00% | +4.44 | 1.047 | 1.000 | +0.0465 | 70.08% | 0.000 |

Opinion Labs (n in band = 34):

| Bucket | n | Expected | Realised | Gap pp | Implied odds | Fair odds (realised) | EV/$1 before costs | Wilson 95% lower WR | Kelly from Wilson lower |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 79%-82% | 1 | 80.00% | 100.00% | +20.00 | 1.250 | 1.000 | +0.2500 | 20.65% | 0.000 |
| 82%-85% | 4 | 83.82% | 75.00% | -8.82 | 1.193 | 1.333 | -0.1053 | 30.06% | 0.000 |
| 85%-88% | 5 | 86.44% | 100.00% | +13.56 | 1.157 | 1.000 | +0.1569 | 56.55% | 0.000 |
| 88%-91% | 5 | 89.94% | 100.00% | +10.06 | 1.112 | 1.000 | +0.1119 | 56.55% | 0.000 |
| 91%-94% | 8 | 92.76% | 87.50% | -5.26 | 1.078 | 1.143 | -0.0567 | 52.91% | 0.000 |
| 94%-97% | 12 | 95.57% | 100.00% | +4.43 | 1.046 | 1.000 | +0.0464 | 75.75% | 0.000 |

Small buckets cannot support conclusions on their own; that is exactly why
Kelly here comes from the Wilson lower bound.

## Agent strategy

| Venue | Mode | Trades | Win rate | PnL | Max drawdown |
|---|---|---:|---:|---:|---:|
| Polymarket | unfiltered | 1 | 0.00% | $-8.38 | 0.84% |
| Polymarket | band 79–97% | 0 | — | $+0.00 | 0.00% |
| Kalshi | unfiltered | 0 | — | $+0.00 | 0.00% |
| Kalshi | band 79–97% | 0 | — | $+0.00 | 0.00% |
| Opinion Labs | unfiltered | 0 | — | $+0.00 | 0.00% |
| Opinion Labs | band 79–97% | 0 | — | $+0.00 | 0.00% |

The heuristic never traded inside the band in any venue: favourite-longshot
shrinkage pushes the favourite's edge negative, and the underdog side rarely
clears the 3-point threshold. Its unfiltered trades lost money in this sample.
Calibration of the market is what this backtest verifies. An agent edge is
not proven.

Rerun 26 Dec 2026 after the pipeline restructure: band calibration
unchanged; agent trades Polymarket 3 -> 1 ($-55.39 -> $-8.38), Opinion
9 -> 0 ($-121.37 -> $0). Fewer, smaller losses from tighter parameters,
not an edge. See BACKTEST-PIPELINE.md.

## Limits

- Small, era-specific samples: Polymarket 2023, one Kalshi weather series
  2021–2022 with correlated strikes, Opinion launch era. Not a census.
- One entry snapshot at close − 24h. Earlier or intraday entry can differ.
- Uniform fee/slippage assumptions, not venue-exact schedules.
- Bucket EV uses the bucket mean price; per-market prices vary inside a bucket.

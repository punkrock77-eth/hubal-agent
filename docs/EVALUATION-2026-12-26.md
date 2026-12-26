# Backtest evaluation — 26 Dec 2026

One day of backtests, read plainly. Sources:
[BACKTEST-CONTRARIAN.md](../BACKTEST-CONTRARIAN.md),
[BACKTEST-PIPELINE.md](../BACKTEST-PIPELINE.md),
[BACKTEST-4PLATFORM.md](../BACKTEST-4PLATFORM.md), plus the
favourite-band calibration in
[BACKTEST-REAL.md](../BACKTEST-REAL.md) and
[BACKTEST-2026.md](../BACKTEST-2026.md). Costs throughout:
entry at close-24h, slippage +0.005, fee 1% of stake. Stake is
the agent's own pipeline decision (compounding $10,000 paper
bankroll per platform in the four-platform runs), never flat;
flat $10 figures are reference only.

## What the numbers actually showed

**Raw contrarian loses.** Fading every crowded market with no
fundamental filter lost heavily in almost every venue/period:
Polymarket 2024 fade -$303 flat, 2025 -$393.90, Kalshi 2026
-$117.59. The crowded side is usually right; fading it buys
longshots that bleed. Exceptions: Polymarket 2026 (fade
+$789.13, z=+3.12 — crowded favourites genuinely overpriced in
that sample) and Kalshi earliest (+$23.55, z=+0.73, inside
noise). One regime flipping sign is not an edge. Following the
crowd roughly breaks even before costs and loses after them.
Conclusion: opposing the crowd only makes sense when
fundamentals diverge strongly and cross-confirm — and that
filter itself is still untested (below).

**A +5% profit target breaks binary payoff.** Modelled as a
settlement cap bound (caches carry no intra-trade price path,
so winner profit was capped at +5% of stake; losers that may
have touched +5% first got no credit — a pessimistic bound,
stated). It made every platform worse: predict.fun aggressive
went from +0.38% to -4.00%, Polymarket conservative from
-0.62% to -8.01%. The reason is structural: binary winners pay
far more than 5% of stake, losers lose the full stake. Cutting
winners small destroys the payoff shape. The profit target was
removed the same day it was tested.

**Drawdown stops cut both ways.** On Polymarket, aggressive:
-5% stop ended -5.77%, -10% stop ended -10.65%, no stop ended
-2.22% after an observed -13.45% max drawdown. Moderate: -5%
stop ended -5.03% (halted before recovery), -10% stop and no
stop both ended -1.37% (observed maxDD 9.17%). A tight stop
saves the aggressive run and kills the moderate run's
recovery; no stop lets a bad regime bleed untruncated — in a
regime that never recovers, that bleed just continues. Shipped
configuration is currently no drawdown stop and no profit
target (user-set 26 Dec 2026), with per-position, per-group
(4%) and total-exposure caps still binding. That is a risk
choice, not a finding that stops are wrong.

**Gate width decides whether the agent acts at all.** The old
3pp edge gate made 3 trades from 1,034 markets — too passive
to evaluate. Loosening to 1pp without a floor mostly bought
deep longshots (win ~11%, worst period -10.2% under the old
stop), so the shipped gate pairs 1pp (0.5pp for confirmed
candidates) with a thin-edge longshot floor (skip thin edges
below 0.15 implied). Result: 50 trades across the pipeline
samples, win 18%, aggregate -$364 on $80k of period bankrolls,
max drawdown 3.5% — near breakeven after costs, with enough
decisions to audit. Activity for forward-testing, not profit.

**Per platform, four-platform three-run** (longest cached
range each: Polymarket 2023-2026, Kalshi 2021-2026 with a
2022-2025 cache gap, Opinion 2025-2026, predict.fun 2026;
aggressive / moderate / conservative, no stop, no target):

| Platform | Trades | Win rate | Return agg/mod/cons | MaxDD agg |
|---|---:|---:|---|---:|
| Polymarket | 39 | 17.9% | -2.22% / -1.37% / -0.62% | 13.45% |
| Kalshi | 0 | — | 0% / 0% / 0% | 0% |
| Opinion | 9 | 22.2% | -2.49% / -1.66% / -0.83% | 3.62% |
| predict.fun | 22 | 81.8% | +0.38% / +0.27% / +0.01% | 4.68% |

predict.fun is the only positive platform in every run, but
the return is small and the sample is correlated neg-risk
sub-markets, so the effective sample is smaller than n=22 and
the win rate flatters. Kalshi made zero trades in every run
(venue haircut 0, so nothing cleared the gate; top skip
reasons EDGE_BELOW_THRESHOLD and wide spreads). Polymarket
and Opinion were negative in every variant. Aggressive sizing
scaled the bleed along with the wins; moderate traded the same
count with roughly half the drawdown.

## What was NOT tested

The fundamental layer — insider Form 4 clusters, news
blackout/surprise, macro regime, political risk, X FOMO/noise,
and the buy-the-rumour/sell-the-fact timing — never entered a
historical backtest. There is no clean public historical join
of those timestamps to these markets, the caches carry no
intra-trade price path, and no historical signal was invented
to fill the gap. Those layers are tested only by scenario unit
tests. They are risk discipline, not measured alpha.

## Verdict

Edge: not proven. Every variant aggregates between slightly
negative and roughly breakeven after costs; nothing here is
convincing profit. What improved today is decision discipline:
an active gate with a longshot floor, cross-confirmed
contrarian flags instead of raw fading, no winner-capping, and
reason codes on every decision.

## Next step

Forward-test on paper, live. The ForexFactory calendar feed
and Investing.com RSS headlines are live inputs now
([FOREXFACTORY-CALENDAR.md](FOREXFACTORY-CALENDAR.md),
[INVESTING-NEWS.md](INVESTING-NEWS.md)); `forward_test.py
--live` logs structured paper decisions with no orders and no
key ([FORWARD-TEST.md](FORWARD-TEST.md)). Judge the agent by
that log — how many cross-confirmed contrarian candidates
appear live and their realised win rate — not by another
rerun of the same caches.

## Main band moved to 88-98% (26 Dec 2026)

The display/calibration main band is now 88-98% favourite side, with
realised win rate as the headline number; the old 79-97% band stays as
a labelled comparison. Same caches, same method, machine report in
`BACKTEST-BAND-88-98.md`. 2026 sample: Polymarket n=55 realised
83.64% vs expected 94.69% (gap -11.05 pp, flat -$73.02); Kalshi n=89
realised 95.51% vs 94.78% (+0.72 pp, -$6.30); Opinion n=4 realised
100.00% vs 92.10% (too small to read); predict.fun n=163 realised
98.16% vs 95.47% (+2.69 pp, +$20.78). Conclusion unchanged: heavy
Polymarket favourites overpriced in that sample, the rest within
noise, edge not proven. Venue haircuts were measured in the 79-97%
band and are unchanged.

## Full rerun with 88-98% pipeline haircuts (26 Dec 2026)

Haircuts recalibrated in the 88-98% band, same shrink rules:
Polymarket -0.7pp (pooled gap -1.31pp, n=176, sign flip), Kalshi 0
(+0.19pp, n=122), Opinion +0.5pp cap (+2.32pp, n=43), predict.fun
+0.9pp (+2.69pp, n=163, correlated). Flat $10 report is the band
table above. Non-flat agent-stake rerun, 3 runs x 4 platforms,
$10,000 compounding (`BACKTEST-4PLATFORM.md`): Polymarket 23 trades
win 13.0%, aggressive -7.694% / moderate -5.175% / conservative
-2.610%; Kalshi 0 trades; Opinion 9 trades win 22.2%, -2.936% /
-1.960% / -0.982%; predict.fun 15 trades win 86.7%, +5.750% /
+3.811% / +1.518%. The predict.fun gain is in-sample (haircut
measured on the rows it traded, correlated submarkets) and
Polymarket got worse, not better. Edge still not proven.

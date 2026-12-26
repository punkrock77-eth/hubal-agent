# Paper race mode

`agent/race.py` simulates predicted.gg-style paper races. It exists
because we ran two real ones (make.fun bounties, 22-23 Dec 2026,
$100k paper per fresh agent, no deposit) and both taught the same
lessons the hard way:

| Race | Result | Lesson |
|---|---|---|
| Tidewater (crypto) | flat $99,208, -0.79%, MPPM -2.958, 885/899 | drawdown stop only checked per 15-min tick; exit overshot the stop |
| Harborlight (stocks) | ~$100,076, +0.076%, MPPM positive, outside paid top 25 at last check; official result pending | quiet book, still outside paid top 25 |

## Rules modelled

- **Fee 0.1% of notional per trade**, entry and exit. On a 0.90
  contract that is ~0.11 probability points of edge needed just for
  the entry fee; `race_stake` refuses stakes whose edge does not
  clear it.
- **Stops checked only at tick boundaries** (15 minutes). A breach
  inside a tick does nothing; the exit fills at the next tick price,
  however far past the stop that is. Size for the overshoot, not for
  the stop level.
- **Scoring is MPPM, gamma=10** (Manipulation-Proof Performance
  Measure, Goetzmann et al.), paid places only when MPPM > 0. With
  gamma=10 variance is punished so hard that a flat book scores 0 and
  most active books score negative. Both real races are consistent
  with that; neither proves an edge.
- **Drawdown stop -10% from peak** by default (`drawdown_stop_pct`,
  user-set 26 Dec 2026, reset from -5% the same day; same default as
  pipeline/backtests), checked only at tick boundaries, so exits can
  overshoot it.
- **Profit target +5% per trade** by default (`profit_target_pct`,
  user-set 26 Dec 2026): a position whose unrealised profit reaches
  +5% of its stake at a tick boundary is closed there (exit fee
  charged, fill may overshoot).
- **Aggressive profile is the default** (user-set 26 Dec 2026):
  half-Kelly, 3% of bankroll per position, 15% total exposure
  (`RaceConfig`). Moderate (2%/10%) and conservative (quarter-Kelly
  1%/5%) remain via `RaceConfig.from_profile`. Honest risk: MPPM
  gamma=10 punishes this variance hard, one tick can gap through
  the stop, and the aggressive backtest run hit the drawdown stop
  on Polymarket (-10.65%) where moderate lost -1.37%.

## Correlation guard (scan/paper)

The 24 Dec 2026 backtests showed correlated submarkets everywhere:
predict.fun's 187 in-band markets are neg-risk submarkets, Kalshi's
sample is same-day temperature strikes. Counting them as independent
overstates n and stacking them is one bet in many hats. Markets now
carry a `group` (Polymarket neg-risk id / parent event, Kalshi
`event_ticker`) and `apply_correlation_cap` limits stake per group
(default 4% of bankroll) before the 10% basket cap, in both the CLI
and MCP paths. A relative-spread guard also skips markets whose
spread exceeds 25% of the smaller side's value, where the absolute
0.10 spread cap was lax on heavy favourites.

## Try it

```bash
python3 examples/race_demo.py   # deterministic, offline
python3 -m unittest tests.test_race_and_guards -v
```

Paper simulation only: no orders, no keys, no wallet, no proven edge.

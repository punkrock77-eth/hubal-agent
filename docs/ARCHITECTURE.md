# Architecture — one decision pipeline

Restructured 26 Dec 2026. All logic that used to be scattered —
favourite band, Wilson Kelly, race mode, correlation/spread guards,
fundamentals, contrarian crowding, news execution — now flows
through one pipeline with parameters in one place
(`agent/parameters.py`), each parameter justified by a backtest
number or labelled a judgement cap. Paper/scan only; the shipped
live adapter still refuses orders. No edge is claimed anywhere.

## Pipeline (per market, `agent/strategy.py: decide`)

```
scan price
  -> 1 price heuristic     implied + momentum (x0.10, cap 1pp)
                           + longshot shrink 0.02*(0.5-p)
                           + wide-spread shrink (cap 2pp)
  -> 2 venue calibration   favourite-band haircut per venue
                           (measured gaps, shrunk; band only)
  -> 3 crowding            extreme price + momentum + volume/OI
                           + sentiment -> crowded YES/NO or none
  -> 4 fundamentals        insider / macro / politics modifier,
                           oriented, shift cap 5pp, size <= base
  -> 5 news state          PRE_NEWS -> BLACKOUT -> FACT -> POST_FACT
                           state machine, cross-confirmation rule,
                           reason codes (supersedes stage 6)
  -> 6 contrarian          legacy divergence assessment, only when
                           no news decision supplied; extra cap 3pp
  -> 7 model probability   fair = clamp(price + shifts),
                           total non-price shift cap 8pp
  -> 8 sizing              half-Kelly on half-shrunk edge,
                           per-market cap 2% bankroll,
                           size multiplier clamped [0, 1]
  -> 9 guards              blackout / band / liquidity / spread
                           (absolute + relative) / min edge 3pp
  -> action + reason codes PAPER_BUY or SKIP, every stage logged
```

Per scan (`agent/pipeline.py: run_pipeline`, used by CLI and MCP —
one copy, no drift): sort by edge, then correlation-group cap 4%,
basket cap 10%, daily-loss cap 5%. Race mode (`agent/race.py`) is a
separate paper race simulator (0.1% fee, tick
stops, MPPM gamma=10, quarter-Kelly 1%/5% caps); it shares Kelly
math and the same no-edge honesty, not the scan pipeline.

## News state machine (stage 5, `decide_news`)

| State | Window | Actions |
|---|---|---|
| PRE_NEWS | release in <=72h | crowded+diverging+confirmed -> CONTRARIAN_CANDIDATE; agree -> FOLLOW_SMALL; else REDUCE |
| BLACKOUT | -2h..+0.5h high-impact | SKIP, size 0 |
| FACT | +0.5h..4h | in-line -> REDUCE neutral, no fade; surprise against crowd -> SKIP; with crowd -> FOLLOW_SMALL; missing actual -> SKIP |
| POST_FACT | 4h..24h, decay half-life 8h | same classification, shifts decayed |
| NONE | no event / stale >24h | NEUTRAL |

Cross-confirmation: a contrarian flag needs at least one independent
signal pointing the same way — insider cluster, macro regime
(|score| >= 0.35), or extreme crowding (score >= 0.75). News alone
may only REDUCE or SKIP. Insider cluster and macro both strong
(|score| >= 0.50) in opposite directions -> SKIP `SIGNAL_CONFLICT`.
Surprise z uses per-release scales (CPI 0.1pp, NFP 50k, FOMC 0.25pp,
unemployment 0.1pp, …) unless the event carries its own
`surprise_scale`. Every decision emits a structured log row
(state, z, action, size, reason codes) into the paper ledger for
forward-test audit.

## Parameters: old vs new, and why

| Parameter | Old | New | Evidence |
|---|---|---|---|
| Momentum weight/cap | x0.25 / 3pp | x0.10 / 1pp | Following the crowd broke even before costs, lost after, every period (BACKTEST-CONTRARIAN) |
| Longshot shrink | 0.04 | 0.02 | Venue haircut now carries the measured part; both full = double-count, manufactured longshot trades |
| Venue haircut | none | Poly -0.7pp, Kalshi 0, Opinion +0.5pp, predict.fun +0.9pp (88-98% band only) | Pooled 88-98% band gaps -1.31 / +0.19 / +2.32 / +2.69pp, shrunk for sign flips, small n, correlation (parameters.py) |
| Kelly edge input | point edge | half-shrunk edge | Wilson lower-bound Kelly = 0.000 in every bucket |
| Size multiplier ceiling | 1.25 | 1.0 | No proven edge to lever; modifier may only cut |
| Fundamental shift cap | 5pp | 5pp (kept) | ~largest band-gap SE (4.2pp); ceiling, not expectation |
| Contrarian extra cap | 3pp | 3pp (kept) | Raw fading lost heavily; extra shift stays small |
| Total non-price shift | uncapped sum | 8pp cap | Stages must not stack past their caps |
| Min edge | 3pp | 1pp active gate + 0.15 thin-edge side floor; confirmed candidates 0.5pp | 3pp made 3 trades/1,034 markets; loosening without floor buys deep longshots (win 11%, worst period -10.2%); 1pp+floor = 50 trades, aggregate -$364/8 periods, worst -3.5% (BACKTEST-PIPELINE gate grid) |
| Drawdown stop | -10% / -5% same-day experiments | **none** | User-set 26 Dec 2026: removed. Nothing halts on peak-to-trough loss; maxDD reported observed. Risk: bad regime bleeds untruncated (aggressive Polymarket maxDD -8.82% observed, 88-98% rerun) |
| Profit target | +5% per trade same-day experiment | **none** | User-set 26 Dec 2026: removed. Settlement-cap bound had made every platform worse (binary winners >>5% of stake, losers -100%) |
| Sell-the-fact | removed same day, then restored | **buy the rumour, sell the fact** | User-set 26 Dec 2026: in-line FACT into a crowd = cross-confirmed contrarian candidate (`SELL_THE_FACT`) |
| Default profile | moderate-ish | **aggressive** (gate 1pp, confirmed 0.5pp, strong cap 3%, total 15%, half-Kelly, no DD stop/TP) | User-set 26 Dec 2026; moderate/conservative via `from_profile`. Aggressive Polymarket -7.69% / maxDD -8.82% observed vs moderate -5.18% (BACKTEST-4PLATFORM, 88-98% rerun) |
| Confirmed sizing | multiplier ceiling 1.0, cap 2% | strong confirmed: multiplier to 1.25, cap 3%, Kelly shrink 0.75; total exposure 10% -> 15% | Aggression follows cross-confirmation; sizing_aggressive proxy scales bleed too (worst -5.2% vs -3.5% moderate), so it is gated on confirmation; group cap 4% and daily-loss cap unchanged, no drawdown stop |
| News confirmation | none | required for contrarian flag | Raw contrarian backtest: crowd usually right |
| Race sizing | quarter-Kelly 1%/5% | aggressive default half-Kelly 3%/15% | User-set 26 Dec 2026; MPPM gamma=10 punishes variance, stated in RACE-MODE.md |

## Backtest after restructure

Band calibration and follow/contrarian numbers rerun identical
(they do not depend on agent parameters). Agent trades changed with
the parameters and are reported in BACKTEST-2026.md /
BACKTEST-REAL.md. Three-variant comparison (restructured /
conservative / no-calibration, same venues/periods/costs):
BACKTEST-PIPELINE.md. Fundamental/news layers remain unbacktestable
historically — no timestamp join exists in the caches — and are
forward-test paper discipline, not alpha.

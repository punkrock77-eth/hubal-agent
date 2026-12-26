# Hubal Agent

<img src="assets/hubal-logo-spin.gif" alt="Hubal Agent logo" width="220">

Hubal Agent scans public prediction markets on Polymarket and Kalshi,
estimates a fair probability with a small heuristic, and prints signals
with the reasoning attached. I built it on 24 Dec 2026 to test one
question honestly: is there a systematic gap between market price and
realised win rate, especially in the 79-97% favourite band? So far the
answer is "not proven" - see the backtest section. Most scans return
SKIP, and that is the correct behaviour.

It runs on Python 3.10+ standard library only. No accounts, no keys,
no dependencies for the default mode.

> **Risk warning.** The heuristic here is **not a proven edge**.
> Prediction markets are usually well calibrated. Backtest numbers in
> this repo prove the pipeline runs, not that it makes money. You can
> lose money trading prediction markets. Default mode is read-only
> scanning. Auto-trade is opt-in, needs your own keys, and ships
> **without** an order implementation (see [Modes](#modes) and
> [SECURITY.md](SECURITY.md)).

## Modes

You choose the mode explicitly. There is no silent escalation.

| Mode | Flag | What it does | Keys | Orders |
|---|---|---|---|---|
| **scan** (default) | `--mode scan` | Live prediction scanning only. Prints signals with reasoning. Records nothing. | none | never |
| **paper** | `--mode paper` | Same signals, appended to a local paper ledger (`logs/paper_ledger.jsonl`) so you can audit decisions over time. | none | never |
| **auto-trade** | `--mode auto-trade --i-understand-live-risk` | Opt-in live-execution *interface*. Refuses unless risk is acknowledged, your own venue credentials are in environment variables, risk limits validate, the kill switch is off, **and** you implemented a venue adapter yourself. The shipped adapter raises `LiveTradingDisabled` rather than place an order. | your own, via env | only via your adapter |

Kill switch (halts auto-trade immediately):

```bash
export PREDICTION_MARKET_KILL_SWITCH=1   # or: touch KILL_SWITCH
```

## Install and run

Python 3.10+, **standard library only** - nothing to install.
Step-by-step for Linux/macOS/Windows, env vars, MCP setup and
troubleshooting: [docs/INSTALL.md](docs/INSTALL.md).

```bash
git clone https://github.com/punkrock77-eth/hubal-agent
cd hubal-agent

python3 main.py                                  # scan sample markets (offline)
python3 main.py --live                           # scan live Polymarket + Kalshi
python3 main.py --live --mode paper              # live scan + paper ledger
python3 main.py --live --prob-band 0.79 0.97     # favourites band only
python3 main.py --config examples/config.example.json --live
python3 main.py --backtest                       # sample backtest per venue
python3 main.py --backtest-live                  # public historical data
python3 -m unittest discover -s tests -v         # 50 tests
```

Optional install as a CLI: `pip install .` then `hubal-agent --live`.

Demo (real recorded output, sample data): [docs/demo-transcript.txt](docs/demo-transcript.txt)
(asciinema cast: [docs/demo.cast](docs/demo.cast), video: [docs/demo.mp4](docs/demo.mp4)).

## How it works

1. **Read** public markets, unauthenticated, read-only:
   - Polymarket Gamma API (`gamma-api.polymarket.com`)
   - Kalshi public market API (`api.elections.kalshi.com`), including
     settled markets via `/historical/markets`
   - predict.fun (BNB Chain binary markets): the mainnet API
     (`api.predict.fun`) requires a free API key from its developer
     console. With a key, resolved-market history is readable
     (`backtest_predict_fun.py`, key via `PREDICT_FUN_API_KEY` env).
     Its testnet API is public without a key; testnet prices are not
     real-money history and are never backtested as such.
     predicted.gg is a different site (paper stock/crypto races); its
     prediction class is closed and it has no binary history, n=0.
2. **Estimate fair probability** from the implied probability with
   small capped adjustments (below). Every adjustment is logged.
3. **Flag mispricing** only when edge ≥ `--min-edge` (default 3
   probability points), liquidity/spread pass risk limits, and the
   implied probability is inside the configured band.
4. **Size** with half-Kelly, capped at 2% of bankroll per market and
   10% total exposure.
5. **Execute** via dry-run adapter (scan/paper) or refuse (auto-trade
   without a user adapter).

## The math

### Implied probability and fair probability

A binary contract priced at `p` pays 1 if YES, 0 if NO, so the market's
implied probability is just the price. The heuristic starts there —
markets are usually well calibrated — and applies three small, capped,
logged adjustments:

```
momentum_adj  = clamp(0.25 * price_change_24h, -0.03, +0.03)
shrink_adj    = 0.04 * (0.5 - p)                      # favourite-longshot shrinkage
spread_adj    = shrink toward 0.5 when spread > 0.05, capped at 0.02
fair          = clamp(p + momentum_adj + shrink_adj + spread_adj, 0.01, 0.99)
edge          = fair - p                              # per side (YES and NO both checked)
```

### Expected value

Buying one contract at price `p` with true win probability `q`:

```
EV per unit staked = q * (1/p - 1) - (1 - q)
```

Break-even is exactly `q = p`: if the market price already equals the
real win rate, EV is zero before fees and negative after. Every signal
prints `ev_per_unit` computed from the fair estimate. A positive number
only means "positive **if** the heuristic is right".

### Kelly sizing

For a binary contract, full Kelly fraction of bankroll is

```
b = (1 - p) / p          # net odds
f = (q*b - (1 - q)) / b  # q = fair probability of the side bought
stake = min(bankroll * f / 2, bankroll * 0.02)   # half-Kelly, 2% cap
```

Half-Kelly with a hard cap is deliberate: Kelly assumes `q` is known,
and here `q` is a heuristic guess. Overbetting a wrong `q` is how
bankrolls die. Honest consequence: at the default 2% cap, the cap binds
whenever Kelly > 0.04 — nearly always at the 0.03 minimum edge — so
sizing is effectively flat 2% until the owner picks a genuinely varying
rule. Each signal logs which constraint bound it (`binding=...`).
Alignment analysis + options: `docs/SIZING-AND-BASKET-CAP.md`. The 10%
total-exposure basket cap is enforced in both the CLI and MCP paths
(excess signals demoted to SKIP before the paper ledger); paper scoring
template/rules: `docs/PAPER-SCORING-LEDGER.md`.

### The 79–97% probability band

`--prob-band 0.79 0.97` restricts signals to heavy favourites. Why
this band is interesting to study, and why it is dangerous:

- At price 0.79–0.97 you win often and small: profit per unit is
  `1/p - 1`, i.e. +26.6% at 0.79 down to +3.1% at 0.97. One loss costs
  the full stake, wiping out roughly 4 wins at 0.79 or 32 wins at 0.97.
- The only question that matters is calibration: do contracts priced
  at, say, 0.90 actually resolve YES ~90% of the time? If they resolve
  YES 92% of the time, EV/unit = 0.92*(1/0.90-1) - 0.08 = +0.022.
  If they resolve YES 88% of the time, EV is negative.
- So band performance must be judged bucket by bucket
  (79–85%, 85–90%, 90–95%, 95–97%): expected win rate (mean price)
  vs realised win rate, sample size per bucket, and EV after fees.
  A high win rate alone proves nothing — at 0.95 you *should* win 95%
  of the time just to break even.

### Calibration and Brier score

Backtests report the Brier score, `mean((fair - outcome)^2)` with
outcome 1/0. Lower is better; always predicting the base rate gives a
reference score. Calibration (predicted probability vs realised
frequency per bucket) matters more than raw win rate: it is the direct
test of whether price = win rate (no edge) or a systematic gap exists.

## Backtest results

### Sample backtest (synthetic, plumbing proof only)

Labelled synthetic data in `data/`, 120 markets/venue, paper bankroll 1,000:

| Venue | Trades | Win rate | PnL | Max drawdown | Brier |
|---|---:|---:|---:|---:|---:|
| Polymarket | 3 | 0.0% | -25.78 | 2.58% | 0.1722 |
| Kalshi | 0 | — | 0.00 | 0.00% | 0.2021 |
| predict.fun (paper-style) | 0 | — | 0.00 | 0.00% | 0.1915 |

These numbers are **not** evidence of profitability. They exist so a
fresh clone can verify the pipeline end to end.

### Real-data backtest (24 Dec 2026, rerun 25 Dec from cleared cache)

Full report with per-bucket calibration tables: [BACKTEST-REAL.md](BACKTEST-REAL.md)
(reproduce with `python3 real_backtest.py`; raw cache in `data/real_cache.json`).

Method, same for every venue: entry snapshot = last public price at or
before close - 24h; band = favourite-side probability 0.79-0.97;
costs stated up front (slippage +0.005 on entry, 1% fee on stake);
expected win rate = mean market probability, realised = actual
favourite win rate.

Earliest history that could actually be retrieved: Polymarket entry
prices start 2023-01-03 (2020-2022 markets exist but their price
history is empty/retired; 64 usable markets, 37 in band). Kalshi
2021-08-07 to 2022-02-02, one NYC temperature series, strikes on the
same day are correlated (242 usable, 73 in band). Opinion Labs
(launch era, Oct 2025 onward; 92 usable, 34 in band on the 25 Dec rerun). predict.fun is not in
this earliest-history sample; its 2026 row is below. predicted.gg has no
binary history at all (prediction class closed, zero public prediction
events, checked 24 Dec 2026), so its row is n=0 - a data fact, not a result.

| Venue | n in band | Expected WR | Realised WR | Gap | z | Flat $10 favourite PnL after costs |
|---|---:|---:|---:|---:|---:|---:|
| Polymarket | 37 | 94.59% | 97.30% | +2.71 pp | 0.73 | +$5.40 on $370 |
| Kalshi | 73 | 86.64% | 87.67% | +1.03 pp | 0.26 | -$1.75 on $730 |
| Opinion | 34 | 90.94% | 94.12% | +3.17 pp | 0.64 | +$6.75 on $340 |
| predict.fun | 0 in this sample | - | - | - | - | see 2026 report |
| predicted.gg | 0 | - | - | - | - | no binary history exists |

Plain reading: in the 79-97% band the market price already equals the
realised win rate within statistical noise (|z| < 1 everywhere). No
systematic mispricing showed up. After costs, flat-betting favourites
in this band was roughly zero to slightly negative, except the small
Polymarket sample. The agent heuristic itself never traded inside the
band (favourite-longshot shrinkage pushes favourite edge negative)
and its unfiltered trades lost money in this sample (Polymarket
3 trades, -$55.39; Opinion 9 trades, -$121.37; Kalshi 0 trades).
That is the honest state: calibration verified, edge not proven.

### 2026 live-data backtest (24 Dec 2026, rerun 25 Dec from cleared caches)

Full report: [BACKTEST-2026.md](BACKTEST-2026.md). Same band and costs,
markets closing in calendar 2026. Polymarket top-volume favourites were
overpriced (expected 89.95%, realised 74.51%, n=51, z=-3.67), reproduced
exactly on rerun. Kalshi flipped from +4.80 pp (z=+1.49, n=90) to -0.23 pp
(z=-0.08, n=111) and Opinion's sample shrank (usable 98 -> 71, band n=17,
realised 100%, z=+1.72) because their sampling strides over a growing
settled set — day-to-day churn that size means none of these gaps is
stable enough to trade on. predict.fun, added the same day
once a free API key was connected: 240 usable DEFAULT resolved markets
(top-volume sample, correlated neg-risk submarkets), 187 in band,
expected 93.95%, realised 96.79%, gap +2.84 pp, z=1.63, flat $10
favourite +$27.91 on $1,870 after costs. Slightly cheap, still within
noise, and the effective sample is smaller than n because submarkets
correlate. The agent heuristic again never traded inside the band.

## Paper race mode + correlation guard (25 Dec 2026)

Two real predicted.gg paper races ($100k paper, 22-23 Dec 2026) fed
`agent/race.py`: 0.1% fee per trade, tick-boundary pricing,
MPPM gamma=10 scoring, no drawdown stop, no profit target. Sizing now defaults
to the aggressive profile (below). Tidewater finished -0.79%
(MPPM -2.958) after its stop gapped; Harborlight +0.076%, outside the paid top 25 at last check (official result pending).
Neither proves an edge. Details: [docs/RACE-MODE.md](docs/RACE-MODE.md),
demo: `python3 examples/race_demo.py`.

The shipped default profile is **aggressive**
(user-set 26 Dec 2026): gate 1pp, confirmed candidates 0.5pp,
strong-confirmed cap 3%, total exposure 15%, half-Kelly, no
drawdown stop, no profit target, buy-the-rumour/sell-the-fact
logic. Moderate (cap 2%, total
10%) and conservative (cap 1%, total 5%, quarter-Kelly) remain
available via `RiskLimits.from_profile` / `RaceConfig.from_profile`.
Honest risk: without a drawdown stop a bad regime bleeds
untruncated — aggressive Polymarket reached -13.45% observed
max drawdown before recovering to -2.22% (39 trades, win 17.9%)
in the four-platform backtest, where moderate lost -1.37% and
conservative -0.62%. The removed +5% profit target had made
every platform worse as a settlement cap (binary winners pay
far more than 5% of stake, losers lose the full stake).
See BACKTEST-4PLATFORM.md.

Scan/paper also gained a correlation guard: markets carry their event /
neg-risk group, stake per group is capped (default 4% of bankroll)
before the 15% basket cap (aggressive default), and a relative-spread guard skips books
whose spread exceeds 25% of the smaller side's value.

## Decision pipeline (restructured 26 Dec 2026)

One pipeline for CLI and MCP (`agent/pipeline.py`): scan price ->
venue calibration haircut -> crowding -> fundamentals -> news state
machine -> contrarian -> model probability -> sizing -> guards ->
action with reason codes. Parameters live in `agent/parameters.py`,
each recalculated from the backtests (venue haircuts from measured
favourite-band gaps, shrunk; momentum cut; Kelly on half-shrunk
edge; size multiplier ceiling 1.0). Architecture, state machine and
old-vs-new parameter table: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
Three-variant backtest: [BACKTEST-PIPELINE.md](BACKTEST-PIPELINE.md).
Four-platform three-run backtest over the longest cached range per
platform (Polymarket 2023-2026, Kalshi 2021-2026, Opinion 2025-2026,
predict.fun 2026), one compounding bankroll per platform:
[BACKTEST-4PLATFORM.md](BACKTEST-4PLATFORM.md).
Plain-language evaluation of all 26 Dec 2026 backtests —
what held, what failed, what was never tested, edge not
proven: [docs/EVALUATION-2026-12-26.md](docs/EVALUATION-2026-12-26.md).

## Fundamental modifier + contrarian layer (26 Dec 2026)

`agent/fundamentals.py` adds a bounded modifier from public data:
SEC Form 4 insider cluster buying/selling, high-impact news calendar
(blackout window + surprise direction), macro regime from keyless
FRED CSV (VIX, yield curve, dollar, HY spread; `--fundamentals-live-macro`),
and political event risk as a size cut / blackout, never a direction
guess. Its main job is contrarian discipline: a crowded YES priced on
rumour plus diverging fundamentals flags a contrarian NO candidate;
fundamentals agreeing with the
crowd means follow at half size; a fact surprise against the crowd
means skip, not fight momentum. Hard caps: probability shift at most
5pp (+3pp contrarian), stake multiplier at most 1.0 (1.25 only for
strong cross-confirmed candidates, per-position cap 3% then), all exposure
caps still apply, orientation must be declared (`--orientation`)
before any shift is allowed. Crowding backtested 26 Dec 2026
([BACKTEST-CONTRARIAN.md](BACKTEST-CONTRARIAN.md)): fading crowded
markets without a fundamental filter loses heavily; the divergence
filter itself is unproven — risk discipline, not alpha. Details: [docs/FUNDAMENTALS.md](docs/FUNDAMENTALS.md),
input example: `examples/fundamentals.example.json`.
Investing.com macro headlines enter live via public RSS
(`--investing-news`, verified no-login 26 Dec 2026) as regime
context that may cross-confirm a news decision; the Investing
economic calendar blocks this machine (403), so calendar events
enter as pasted/exported JSON/CSV/HTML input
(`--investing-calendar FILE`) feeding the same state machine.
The ForexFactory calendar feed is live instead
(`--forexfactory-calendar`, public thisweek JSON, cached 6h;
no `actual` field, so live rows drive blackout timing and
post-release no-actual SKIP, never an invented surprise):
[docs/FOREXFACTORY-CALENDAR.md](docs/FOREXFACTORY-CALENDAR.md).
X FOMO/noise is structured snapshot input only (`--x-noise FILE`):
nothing logs into or scrapes X and no account is used; extreme
FOMO raises crowding, noise without fundamentals cuts size.
Details and honest access limits: [docs/INVESTING-NEWS.md](docs/INVESTING-NEWS.md).

## Configuration

Non-secret settings via CLI flags or JSON config
([examples/config.example.json](examples/config.example.json)).
Unknown keys and credential-like keys in config files are rejected.

| Setting | Default | Meaning |
|---|---|---|
| `mode` | `scan` | `scan` / `paper` / `auto-trade` |
| `bankroll` | 1000 | paper bankroll for sizing |
| `min_edge` | 0.01 | active gate (confirmed candidates 0.005; thin-edge longshot floor 0.15) |
| `active_mode` | true | confirmed thin-edge entries + aggressive confirmed sizing |
| `max_stake_pct` | 0.02 | per-market stake cap |
| `max_total_exposure_pct` | 0.15 | total exposure cap |
| `max_group_exposure_pct` | 0.04 | per event/neg-risk group cap (correlation guard) |
| `max_daily_loss_pct` | 0.05 | enforced daily loss cap: today's realized loss + committed paper stake + new stake (worst case) may not exceed this fraction of bankroll |
| `profile` | `aggressive` | default risk profile (user-set 26 Dec 2026); `moderate`/`conservative` via `from_profile` |
| `min_liquidity` | 1000 | skip thinner markets |
| `max_spread` | 0.10 | skip wider spreads |
| `min_probability` / `max_probability` | 0 / 1 | probability band, e.g. 0.79 / 0.97 |

Credentials are **environment-only**, and only relevant if you write
your own auto-trade adapter: `PREDICTION_MARKET_API_KEY`,
`PREDICTION_MARKET_API_SECRET`, `PREDICTION_MARKET_PRIVATE_KEY`
(see [.env.example](.env.example) — names only, never values).
Never hardcode keys, never commit `.env`, never use anyone else's keys.

## Examples

```bash
# Morning scan, favourites only, stricter edge
python3 main.py --live --prob-band 0.79 0.97 --min-edge 0.05 --top 10

# Paper-trade for a week and audit the ledger
python3 main.py --live --mode paper
tail -n 5 logs/paper_ledger.jsonl

# Auto-trade: refuses safely until you implement an adapter
python3 main.py --live --mode auto-trade --i-understand-live-risk
# -> auto-trade refused: no venue credentials in environment ...
```

Custom adapter skeleton: [examples/custom_adapter.py](examples/custom_adapter.py).

## MCP server

`mcp_server.py` exposes Hubal tools to MCP clients (Claude Desktop,
Cursor, any stdio MCP client): `hubal_scan`, `hubal_paper_scan`,
`hubal_backtest`, `hubal_modes`. Standard library only, no listener
socket, and deliberately **no auto-trade tool**. Config examples and
a manual JSON-RPC test: [docs/INSTALL.md](docs/INSTALL.md#mcp-server-claude-desktop-cursor-other-mcp-clients).

## Security model

Summary (full text in [SECURITY.md](SECURITY.md)):

- Read-only by default; **no order-placement code ships in this repo**
- Auto-trade gated by explicit opt-in, risk acknowledgement, your own
  env credentials (presence checked, values never logged), validated
  risk limits, and a kill switch
- Public API data treated as untrusted: HTTPS host allowlist, response
  size cap, timeout, per-host rate limiting, strict numeric validation
- `.gitignore` covers `.env*`, keys, secrets, ledger output
- **Standard library only** — no dependencies to audit or install

## Honest limits

- The heuristic edge is unproven; expect mostly `SKIP`.
- Fees, slippage and partial fills are not modelled in the sample
  backtest; real-data assumptions are stated in BACKTEST-REAL.md.
- Momentum/shrinkage adjustments are hypotheses to validate on
  recorded snapshots before trusting any of it.
- Thin markets can be manipulated; liquidity/spread limits mitigate,
  not eliminate.
- This is research software, not financial advice.

## Structure

```
main.py                 CLI: modes, scan/paper/auto-trade, backtests
agent/config.py         mode, risk limits, kill switch, env credentials
agent/execution.py      dry-run adapter + disabled live adapter interface
agent/models.py         Market, Decision (validated)
agent/venues.py         read-only public API clients (allowlisted)
agent/strategy.py       fair probability, EV, Kelly, risk limits, caps
agent/race.py           paper race mode: tick stops, fees, MPPM gamma=10
agent/parameters.py     central parameters, backtest-justified
agent/pipeline.py       one scan pipeline (CLI + MCP)
agent/fundamentals.py   insider/news/macro/politics modifier + contrarian
                        + news decision state machine
agent/investing.py      Investing.com RSS headlines (live) + calendar
                        input adapter (JSON/CSV/saved HTML)
agent/forexfactory.py   ForexFactory calendar feed (live, cached)
agent/x_noise.py        X FOMO/noise structured snapshot (no scraping)
agent/backtest.py       per-venue PnL / win rate / Brier / drawdown
agent/ledger.py         append-only paper ledger (JSONL)
examples/               config example, custom adapter skeleton
data/                   labelled synthetic sample markets
docs/                   INSTALL.md, PAPER-SCORING-LEDGER.md, RACE-MODE.md,
                        SIZING-AND-BASKET-CAP.md, FUNDAMENTALS.md, ARCHITECTURE.md,
                        demo transcript + cast + video
mcp_server.py           MCP stdio server (scan/paper tools, no auto-trade tool)
real_backtest.py        earliest-history backtest (Polymarket/Kalshi/Opinion)
backtest_2026.py        2026 backtest (same three venues)
backtest_predict_fun.py  2026 predict.fun mainnet backtest (free API key)
tests/                  114 unittests (strategy, modes, security gates, MCP,
                        basket-cap sizing, race mode, correlation guard,
                        fundamentals + contrarian scenarios)
SECURITY.md             security model in full
BACKTEST-REAL.md        earliest-history backtest report
BACKTEST-2026.md        2026 backtest report, all venues with data
```

## Contributing

Open source, MIT, contributions welcome - including good first
issues listed in [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT — see [LICENSE](LICENSE).

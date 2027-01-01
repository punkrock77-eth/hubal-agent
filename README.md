# Hubal Agent

<img src="assets/hubal-logo-spin.gif" alt="Hubal Agent logo" width="220">

Hubal Agent scans public prediction markets on Polymarket and Kalshi,
estimates a fair probability with a small heuristic, and prints signals
with the reasoning attached. I built it on 24 Dec 2026 to test one
question honestly: is there a systematic gap between market price and
realised win rate, especially in the 88-98% favourite band (main band since 26 Dec 2026; 79-97% kept as a labelled comparison)? So far the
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
| **auto-trade** | `--mode auto-trade --i-understand-live-risk --confirm-auto-trade` | Opt-in, **dry-run by default**: decisions pass stake/exposure/daily caps + kill switch and are written to `logs/order_log.jsonl`, but the shipped transport is a mock that sends nothing. `--auto-trade-live` refuses — no venue order transport ships; going live means implementing and testnet-testing your own adapter with your own keys. See [INSTALL.md](INSTALL.md#auto-trade-opt-in-dry-run-by-default). | your own, via env, only for your adapter | mock as shipped; live only via your adapter |

Kill switch (halts auto-trade immediately):

```bash
export PREDICTION_MARKET_KILL_SWITCH=1   # or: touch KILL_SWITCH
```

## Quickstart

Python 3.10+, **standard library only** - no dependencies, no keys,
no orders. Full numbered tutorial (install, scan/paper/race/
forward-test, news flags, profiles, how to trade manually from the
signals, safety audit, troubleshooting): **[INSTALL.md](INSTALL.md)**.

```bash
git clone https://github.com/punkrock77-eth/hubal-agent
cd hubal-agent

python3 main.py                                  # scan sample markets (offline)
python3 main.py --live                           # scan live Polymarket + Kalshi
python3 main.py --live --mode paper              # live scan + paper ledger
python3 main.py --live --prob-band 0.88 0.98     # main favourites band only
python3 main.py --config examples/config.example.json --live
python3 main.py --backtest                       # sample backtest per venue
python3 main.py --backtest-live                  # public historical data
python3 -m unittest discover -s tests -v         # 137 tests
```

Optional install as a CLI: `pip install .` then `hubal-agent --live`.

Verification record (fresh-clone install, agentic-wallet dry-run,
security audit, MCP check — 26 Dec 2026, commit `55053d1`):
[docs/VERIFICATION.md](docs/VERIFICATION.md).

Demo (real recorded output from 24 Dec 2026, before the 26 Dec parameter changes; sample data): [docs/demo-transcript.txt](docs/demo-transcript.txt)
(asciinema cast: [docs/demo.cast](docs/demo.cast), video: [docs/demo.mp4](docs/demo.mp4)).

## Usage: manual, auto, functions

Full guide: **[docs/USAGE.md](docs/USAGE.md)**. In short:

- **Manual (recommended):** `python3 main.py --live --mode paper`
  scans, prints candidates with model probability, suggested stake
  and reason codes, and logs decisions; you execute by hand on your
  venue if your forward-test log ever earns it.
- **Auto (agentic wallet):** dedicated capped wallet, key from
  environment only, stake/exposure/daily limits, kill switch,
  dry-run first (`--mode auto-trade --i-understand-live-risk
  --confirm-auto-trade`). As shipped the transport is a mock and
  live requests refuse — no venue is connected for orders; market
  data for Polymarket/Kalshi is live read-only.
- **Functions:** signal scan with fundamentals/news/contrarian
  layers, `ALERT` candidate/blackout notifications on stdout plus
  optional HTTPS `--webhook-url`, decision log, forward-test, race
  simulator, backtests, read-only MCP tools.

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
2. **Estimate fair probability** from the implied probability with
   small capped adjustments (below). Every adjustment is logged.
3. **Flag mispricing** only when edge ≥ `--min-edge` (default 1
   probability point; 0.5 points for cross-confirmed candidates),
   liquidity/spread pass risk limits, and the implied probability is
   inside the configured band.
4. **Size** with half-Kelly on shrunk edge, capped at 2% of bankroll
   per market (3% for strong cross-confirmed candidates), 4% per
   correlated group and 15% total exposure (aggressive default).
5. **Execute** via dry-run adapter (scan/paper) or refuse (auto-trade
   without a user adapter).

## The math

### Implied probability and fair probability

A binary contract priced at `p` pays 1 if YES, 0 if NO, so the market's
implied probability is just the price. The heuristic starts there —
markets are usually well calibrated — and applies three small, capped,
logged adjustments:

```
momentum_adj  = clamp(0.10 * price_change_24h, -0.01, +0.01)
shrink_adj    = 0.02 * (0.5 - p)                      # favourite-longshot shrinkage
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
stake = min(bankroll * f / 2, bankroll * 0.02)   # half-Kelly, 2% cap (3% strong-confirmed)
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

### The 88–98% probability band (main band)

`--prob-band 0.88 0.98` restricts signals to heavy favourites. This is
the main calibration band since 26 Dec 2026; the old 79–97% band is
kept in the tables below as a labelled comparison only. Why this band
is interesting to study, and why it is dangerous:

- At price 0.88–0.98 you win often and small: profit per unit is
  `1/p - 1`, i.e. +13.6% at 0.88 down to +2.0% at 0.98. One loss costs
  the full stake, wiping out roughly 7 wins at 0.88 or 49 wins at 0.98.
- The only question that matters is calibration: do contracts priced
  at, say, 0.90 actually resolve YES ~90% of the time? If they resolve
  YES 92% of the time, EV/unit = 0.92*(1/0.90-1) - 0.08 = +0.022.
  If they resolve YES 88% of the time, EV is negative.
- So band performance must be judged bucket by bucket
  (88–91%, 91–94%, 94–96%, 96–98%): realised win rate first,
  expected win rate (mean price) next to it, sample size per bucket, and EV after fees.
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

### Real-data band calibration (main band 88-98%, rerun 25 Dec 2026 caches)

Method, same for every venue: entry snapshot = last public price at or
before close - 24h; band = favourite-side probability; costs stated up
front (slippage +0.005 on entry, 1% fee on stake). **Realised WR is
the headline win rate**; expected WR (mean market probability) and the
gap sit next to it. Full machine report:
[BACKTEST-BAND-88-98.md](BACKTEST-BAND-88-98.md), generated by
`backtest_band_88_98.py` from the existing caches. Two samples, kept
separate because they answer different questions.

**2026 sample, main band 88-98%** (markets closing in calendar 2026):

| Venue | Usable | n in band | Realised WR | Expected WR | Gap | z | Flat $10 favourite PnL after costs |
|---|---:|---:|---:|---:|---:|---:|---:|
| Polymarket | 226 | 55 | **83.64%** | 94.69% | -11.05 pp | -3.66 | -$73.02 on $550 |
| Kalshi | 239 | 89 | **95.51%** | 94.78% | +0.72 pp | +0.31 | -$6.30 on $890 |
| Opinion Labs | 71 | 4 | **100.00%** | 92.10% | +7.90 pp | +0.59 | +$2.82 on $40 |
| predict.fun | 240 | 163 | **98.16%** | 95.47% | +2.69 pp | +1.65 | +$20.78 on $1,630 |

Reading: Polymarket heavy favourites were overpriced in this liquid,
geopolitics-heavy sample (realised 83.64% vs expected 94.69%).
Kalshi was calibrated within noise. Opinion's band shrinks to n=4,
too small to read. predict.fun favourites were slightly cheap within
noise (correlated neg-risk submarkets, effective sample < n).

**Earliest-history sample, main band 88-98%** (oldest retrievable data
per venue; predict.fun has no earliest sample run):

| Venue | Usable | n in band | Realised WR | Expected WR | Gap | z | Flat $10 favourite PnL after costs |
|---|---:|---:|---:|---:|---:|---:|---:|
| Polymarket | 64 | 40 | **97.50%** | 95.48% | +2.02 pp | +0.61 | +$2.42 on $400 |
| Kalshi | 242 | 33 | **90.91%** | 92.17% | -1.26 pp | -0.27 | -$9.73 on $330 |
| Opinion Labs | 92 | 43 | **97.67%** | 95.36% | +2.32 pp | +0.72 | +$3.77 on $430 |

All earliest-history gaps sit within statistical noise (|z| < 1).

**Old band 79-97%, comparison only** (2026 sample; full tables in
[BACKTEST-BAND-88-98.md](BACKTEST-BAND-88-98.md) and
[BACKTEST-2026.md](BACKTEST-2026.md)):

| Venue | n in band | Realised WR | Expected WR | Gap | z | Flat $10 PnL after costs |
|---|---:|---:|---:|---:|---:|---:|
| Polymarket | 51 | **74.51%** | 89.95% | -15.44 pp | -3.67 | -$95.51 on $510 |
| Kalshi | 111 | **89.19%** | 89.42% | -0.23 pp | -0.08 | -$21.37 on $1,110 |
| Opinion Labs | 17 | **100.00%** | 85.14% | +14.86 pp | +1.72 | +$27.35 on $170 |
| predict.fun | 187 | **96.79%** | 93.95% | +2.84 pp | +1.63 | +$27.91 on $1,870 |

Venue haircuts in `agent/parameters.py` were recalibrated in the
88-98% band on 26 Dec 2026 with the same shrink rules (Polymarket
-0.7pp, Kalshi 0, Opinion +0.5pp cap, predict.fun +0.9pp) and the
full backtest was rerun; see Report 2 below. That is the honest
state: calibration verified, edge not proven.

## Two real-data reports, kept separate

These two reports use different stake rules and must not be mixed.
Report 1 stakes the same $10 on every favourite: it tests market
calibration, not the agent. Report 2 stakes whatever the agent's
own pipeline decides: it tests the agent.

### Report 1 — Flat $10 per trade (calibration reference)

Source: [BACKTEST-BAND-88-98.md](BACKTEST-BAND-88-98.md) (main band
88-98%, generated from the 2026 and earliest-history caches, rerun
25 Dec 2026). Slippage +0.005, fee 1% of stake, entry close-24h.

2026 sample, flat $10 on every 88-98% band favourite:

| Venue | n in band | Realised WR | Expected WR | Gap | Flat $10 PnL after costs |
|---|---:|---:|---:|---:|---:|
| Polymarket | 55 | **83.64%** | 94.69% | -11.05 pp | -$73.02 on $550 |
| Kalshi | 89 | **95.51%** | 94.78% | +0.72 pp | -$6.30 on $890 |
| Opinion Labs | 4 | **100.00%** | 92.10% | +7.90 pp | +$2.82 on $40 |
| predict.fun | 163 | **98.16%** | 95.47% | +2.69 pp | +$20.78 on $1,630 |

Earliest-history sample, same flat rule, main band: Polymarket n=40,
realised 97.50%, +$2.42 on $400; Kalshi n=33, realised 90.91%,
-$9.73 on $330; Opinion Labs n=43, realised 97.67%, +$3.77 on $430.
Old 79-97% band figures are in the comparison table above.

### Report 2 — Non-flat, agent-decided stake (pipeline)

Source: [BACKTEST-4PLATFORM.md](BACKTEST-4PLATFORM.md) (26 Dec 2026,
generated by `backtest_4platform.py`). One $10,000 paper bankroll
compounding across the longest cached range per platform, stake
sized by the pipeline (Kelly on shrunk edge, caps per profile),
no drawdown stop, no profit target, buy-the-rumour/sell-the-fact
logic. Fundamental/news/insider layers are not in this backtest:
no historical timestamp join exists in the caches.

| Platform (range) | Run | Trades | Win rate | Return | PnL | MaxDD observed |
|---|---|---:|---:|---:|---:|---:|
| Polymarket (2023-01-04..2026-12-09) | aggressive | 23 | 13.0% | -7.694% | $-769.39 | 8.82% |
| Polymarket | moderate | 23 | 13.0% | -5.175% | $-517.45 | 5.95% |
| Polymarket | conservative | 23 | 13.0% | -2.610% | $-261.00 | 3.01% |
| Kalshi (2021-08-07..2026-11-02) | all three | 0 | — | +0.000% | $+0.00 | 0.00% |
| Opinion Labs (2025-10-31..2026-12-31) | aggressive | 9 | 22.2% | -2.936% | $-293.59 | 4.06% |
| Opinion Labs | moderate | 9 | 22.2% | -1.960% | $-196.02 | 2.72% |
| Opinion Labs | conservative | 9 | 22.2% | -0.982% | $-98.17 | 1.37% |
| predict.fun (2026-01-01..2026-12-20) | aggressive | 15 | 86.7% | +5.750% | $+574.96 | 0.76% |
| predict.fun | moderate | 15 | 86.7% | +3.811% | $+381.13 | 0.51% |
| predict.fun | conservative | 15 | 86.7% | +1.518% | $+151.84 | 0.25% |

Reading both honestly: flat 88-98% favourites lost on Polymarket
and Kalshi in the 2026 sample and gained on predict.fun; the agent's
own sizing (rerun 26 Dec 2026 with 88-98% haircuts) lost on
Polymarket and Opinion, made nothing on Kalshi (0 trades), and
gained on predict.fun in every run (+5.750% aggressive, 15 trades,
win 86.7%). That predict.fun gain rests on correlated neg-risk
submarkets and a haircut measured on the same rows it then traded:
in-sample, not proof. Edge not proven either way.

## Paper race mode + correlation guard (25 Dec 2026)

Two real paper races ($100k paper, 22-23 Dec 2026) fed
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
untruncated — aggressive Polymarket reached -8.82% observed
max drawdown and finished -7.69% (23 trades, win 13.0%, rerun
26 Dec 2026 with 88-98% haircuts)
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
| `min_probability` / `max_probability` | 0 / 1 | probability band, e.g. 0.88 / 0.98 (main band) |

Credentials are **environment-only**, and only relevant if you write
your own auto-trade adapter: `PREDICTION_MARKET_API_KEY`,
`PREDICTION_MARKET_API_SECRET`, `PREDICTION_MARKET_PRIVATE_KEY`
(see [.env.example](.env.example) — names only, never values).
Never hardcode keys, never commit `.env`, never use anyone else's keys.

## Examples

```bash
# Morning scan, favourites only, stricter edge
python3 main.py --live --prob-band 0.88 0.98 --min-edge 0.05 --top 10

# Paper-trade for a week and audit the ledger
python3 main.py --live --mode paper
tail -n 5 logs/paper_ledger.jsonl

# Auto-trade dry-run (mock transport, orders logged, nothing sent)
python3 main.py --live --mode auto-trade --i-understand-live-risk --confirm-auto-trade
tail -n 5 logs/order_log.jsonl
# Emergency stop: export PREDICTION_MARKET_KILL_SWITCH=1  (or: touch KILL_SWITCH)
```

Custom adapter skeleton: [examples/custom_adapter.py](examples/custom_adapter.py).

## MCP server

`mcp_server.py` exposes Hubal tools to MCP clients (Claude Desktop,
Cursor, any stdio MCP client): `hubal_scan`, `hubal_paper_scan`,
`hubal_backtest`, `hubal_modes`. Standard library only, no listener
socket, and deliberately **no auto-trade tool**. Config examples and
a manual JSON-RPC test: [INSTALL.md](INSTALL.md#mcp-server-optional).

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
agent/recorder.py       append-only live price snapshots (JSONL)
examples/               config example, custom adapter skeleton
agent/data/             labelled synthetic sample markets (packaged)
data/                   backtest caches and machine reports
INSTALL.md              install + usage tutorial, safety audit
docs/                   PAPER-SCORING-LEDGER.md, RACE-MODE.md,
                        SIZING-AND-BASKET-CAP.md, FUNDAMENTALS.md, ARCHITECTURE.md,
                        demo transcript + cast + video
record_snapshots.py     records live Polymarket prices for later backtests
mcp_server.py           MCP stdio server (scan/paper tools, no auto-trade tool)
real_backtest.py        earliest-history backtest (Polymarket/Kalshi/Opinion)
backtest_2026.py        2026 backtest (same three venues)
backtest_predict_fun.py  2026 predict.fun mainnet backtest (free API key)
tests/                  137 unittests (strategy, modes, security gates, MCP,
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

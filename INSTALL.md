# Installing and using Hubal Agent

Hubal Agent scans public prediction markets, estimates a fair
probability, and prints paper signals with the reasoning attached.
**It does not place orders.** The shipped live adapter refuses to
trade (see [Safety](#safety-what-installing-and-running-this-does-and-does-not-do)).
If you want to act on a signal, you place the trade yourself, manually,
on a venue you chose — see [How to trade with it](#how-to-trade-with-it).

Every command below was run from a fresh clone on 26 Dec 2026
(Python 3.12) before being written here. Usage guide (manual mode,
auto mode with an agentic wallet, function list):
[docs/USAGE.md](docs/USAGE.md).

## 1. Prerequisites

- **Python 3.10 or newer.** Nothing else: the agent uses only the
  Python standard library. There are no third-party dependencies to
  install (`dependencies = []` in `pyproject.toml`), no accounts and
  no API keys for scan/paper mode.
- **git**, to clone the repo (or download the ZIP from GitHub:
  **Code -> Download ZIP**, unzip, and use that folder).

Check your Python:

```bash
python3 --version    # Linux/macOS
py --version         # Windows
```

Older than 3.10? Install a current Python from
https://www.python.org/downloads/ (Windows: tick
"Add python.exe to PATH" in the installer). On Debian/Ubuntu:
`sudo apt install git python3`. On macOS: `xcode-select --install`
for git, then the python.org installer or `brew install python@3.12`.
On Windows PowerShell: `winget install Git.Git Python.Python.3.12`.
These install only git/Python from your OS vendor — this tutorial
never asks you to pipe a downloaded script into a shell.

## 2. Clone and first run (offline sample)

```bash
git clone https://github.com/punkrock77-eth/hubal-agent
cd hubal-agent
python3 main.py
```

Expected: `Sample mode: 4 markets`, then one line per market with
`SKIP` or a paper signal, the implied/fair probability, edge, and the
reasons. Sample mode touches no network. On Windows use `py` instead
of `python3` everywhere below.

## 3. Run the tests

```bash
python3 -m unittest discover -s tests
```

Expected: `Ran 132 tests ... OK` (count grows over time; failures
are what matter).

## 4. Live scan (read-only)

```bash
python3 main.py --live --top 5
```

Reads public Polymarket + Kalshi markets over HTTPS, prints signals,
records nothing, places no orders. Restrict to the main 88-98%
favourite band:

```bash
python3 main.py --live --prob-band 0.88 0.98 --top 5
```

Most lines will say `SKIP`. That is correct behaviour: the gate is
1 probability point of edge (0.5 for cross-confirmed candidates) and
markets are usually well calibrated.

## 5. Paper mode and the decision log

```bash
python3 main.py --live --mode paper
```

Same signals, appended to a local paper ledger at
`logs/paper_ledger.jsonl` (change with `--ledger path`). Nothing
leaves your machine; delete or rotate the file freely.

Forward-test mode records structured decisions for later scoring:

```bash
python3 forward_test.py --live
python3 forward_test.py --live --interval-minutes 15 --scans 96
```

Each scan appends one JSON line to `logs/forward_test.jsonl`
(`--log` to change): timestamp, settings, `orders_placed: false`, and
every decision with venue, side, implied, fair, edge, paper stake,
action and reason codes. Read the paper buys back with:

```bash
python3 -c "
import json
for line in open('logs/forward_test.jsonl'):
    row = json.loads(line)
    for d in row['decisions']:
        if d['action'] == 'PAPER_BUY':
            print(d['venue'], d['side'], d['implied'], d['fair'],
                  d['stake'], d['reason_codes'])
"
```

## 6. News and calendar inputs

All optional; each flag is verified working from a fresh clone.

```bash
# Investing.com economy headlines, public RSS, no login
python3 main.py --live --investing-news --top 3

# Investing economic calendar as a file you exported/pasted
# (the live calendar page blocks some machines with 403; we do not
# work around that). Format: examples/investing_calendar.example.json
python3 main.py --investing-calendar examples/investing_calendar.example.json

# ForexFactory economic calendar, public feed, cached 6h locally
python3 main.py --live --forexfactory-calendar live --top 3

# X FOMO/noise snapshot: structured JSON input only.
# The agent never logs into X, scrapes it, or uses your account.
# Format: examples/x_noise.example.json
python3 main.py --x-noise examples/x_noise.example.json

# Fundamental inputs (insider trades, news events, macro, politics)
python3 main.py --fundamentals examples/fundamentals.example.json --orientation 1

# Macro regime live from keyless FRED CSV
python3 main.py --live --fundamentals-live-macro
```

`--orientation 1` means "YES = risk-on" for the markets you scan;
`-1` the opposite; `0` (default) means unknown, so fundamentals can
only cut size or blackout, never shift probability.

## 7. Paper race demo

```bash
python3 examples/race_demo.py
```

Deterministic paper-race simulation (0.1% fee per trade, MPPM
gamma=10, 15-minute ticks). No network, no orders. See
[docs/RACE-MODE.md](docs/RACE-MODE.md).

## 8. Optional: install as a CLI command

```bash
pip install .
hubal-agent --live --top 5
```

Still zero dependencies. A virtualenv is recommended
(`python3 -m venv .venv && .venv/bin/pip install .`).

## 9. Configuration and risk profiles

Settings live in a JSON file (non-secret only; the loader refuses
anything that looks like a credential):

```bash
python3 main.py --config examples/config.example.json --live
```

The example ships the aggressive default profile: gate 1pp
(confirmed candidates 0.5pp), per-position cap 2% of bankroll
(3% for strong cross-confirmed candidates), correlation-group cap
4%, total exposure cap 15%, half-Kelly sizing, no drawdown stop, no
profit target. Moderate (2%/10% caps) and conservative
(quarter-Kelly, 1%/5% caps) are available in code:

```bash
python3 -c "from agent.config import RiskLimits; print(RiskLimits.from_profile('moderate'))"
python3 -c "from agent.config import RiskLimits; print(RiskLimits.from_profile('conservative'))"
```

or by editing `profile`, `max_stake_pct` and
`max_total_exposure_pct` in your config file. Honest risk: with no
drawdown stop, a bad regime bleeds untruncated — in the 26 Dec 2026
backtest the aggressive profile reached -13.45% observed drawdown on
Polymarket before recovering. See
[docs/EVALUATION-2026-12-26.md](docs/EVALUATION-2026-12-26.md).

## How to trade with it

The workflow is deliberately manual. The agent is the analyst; you
are the trader.

1. **Scan.** `python3 main.py --live --mode paper` (add the news
   flags from step 6 when a macro release is near). Read each
   candidate line: venue, side (YES/NO), implied probability (the
   market price), fair probability (the model estimate), edge
   (fair - implied), suggested paper stake, and the reason codes.
2. **Read the reasons before the stake.** Codes tell you *why*:
   `CONFIRMED_CANDIDATE` / `STRONG_CONFIRMED` mean fundamental, news
   or crowding signals cross-confirm the trade; a contrarian flag
   means the crowd is crowded one way while fundamentals diverge
   (buy-the-rumour/sell-the-fact logic); `BLACKOUT` means a
   high-impact release is inside the no-trade window (-2h to +30min)
   and the agent refuses; signal conflicts also `SKIP`. A `SKIP`
   with a reason is a decision, not a failure.
3. **Paper first.** Let `--mode paper` and `forward_test.py --live`
   accumulate decisions. Score them later against resolved markets:
   filter `action == "PAPER_BUY"` in the log (step 5) and compare
   realised win rate with the implied probabilities recorded at
   decision time. This is the only honest way to learn whether the
   signals help *you*, on *your* venues.
4. **Execute manually, if at all.** If, after paper evidence you
   trust, you decide to trade, you open your chosen venue yourself
   and place the order by hand — or configure the opt-in auto-trade
   framework below, which is dry-run/mock as shipped and refuses
   live execution. Never give this program — or anyone — your seed
   phrase or private key; it never asks for one.
5. **Size like the caps, or smaller.** The suggested stake is
   half-Kelly on shrunk edge, capped at 2% of bankroll per position
   (3% strong-confirmed), 4% per correlated group, 15% total
   exposure in the aggressive default; moderate/conservative caps
   are in step 9. There is no drawdown stop and no profit target by
   design, so your own stop discipline is the only brake.
6. **Respect the warning.** The heuristic is **not a proven edge**.
   Backtests in this repo are negative-to-breakeven after costs on
   three of four platforms, and the fundamental/news layer has never
   been historically backtested. Do not trade real money on these
   signals until your own forward-test log shows a realised win rate
   above implied, over enough trades to matter. You can lose money
   in prediction markets; most participants do.

## Auto-trade (opt-in, dry-run by default)

Auto-trade is **OFF by default**. Turning it on takes three explicit
flags, and even then it runs in **dry-run**: decisions pass every
risk gate and are written to an order log, but the transport is a
mock that sends nothing. No real venue order transport ships in
this repo — Polymarket/Kalshi order APIs need account-owner signing
(EIP-712 / RSA) that you must implement and test yourself, testnet
or paper first. Requesting live execution from the shipped code
refuses. That is stated plainly so nobody mistakes the mock for a
connected venue: **connected venues for orders: none. Mock: yes.**

Step by step:

1. Paper-trade first (steps 5-6 above) until your forward-test log
   shows a realised win rate above implied over enough trades.
   Edge is not proven; auto-trading an unproven heuristic just
   loses money faster and unattended.
2. Set your limits in the config file: `bankroll`,
   `max_stake_pct` (per trade), `max_total_exposure_pct`,
   `max_daily_loss_pct` (daily committed cap). These are enforced
   on every order; an over-limit stake is refused and logged.
3. Enable dry-run auto-trade explicitly:

   ```bash
   python3 main.py --live --mode auto-trade --i-understand-live-risk --confirm-auto-trade
   ```

   Without `--i-understand-live-risk` or `--confirm-auto-trade`
   (or env `HUBAL_AUTO_TRADE_CONFIRM=1`) it refuses and exits.
   Orders that pass the gates append to `logs/order_log.jsonl`
   (`--order-log` to change) with `"status": "dry-run"` and
   `"order_placed": false`. Audit that log like real fills.
4. Keys, only if you write your own live transport: set **your own**
   venue credentials in environment variables
   (`PREDICTION_MARKET_API_KEY` etc., see `.env.example`), never in
   config files, code, or git. The shipped code never reads key
   values into logs; a test proves keys cannot appear in the order
   log. Use a dedicated least-privilege key, never a main wallet
   seed phrase.
5. Live execution: `--auto-trade-live` exists so the refusal is
   explicit — as shipped it logs the refusal and places nothing.
   Going truly live means implementing a transport subclass
   (`examples/custom_adapter.py`), testing it on testnet/paper,
   and accepting that key handling and signing are then yours.
6. **Emergency stop:** `export PREDICTION_MARKET_KILL_SWITCH=1` or
   `touch KILL_SWITCH` in the working directory. The switch is
   rechecked before every order; removing the file/env re-enables
   only on the next explicit run. Ctrl-C stops the process; there
   is no daemon and nothing restarts itself.

Risks, plainly: unattended execution of an unproven heuristic, no
drawdown stop by design, venue/API outages mid-order in any
transport you write, and key compromise if you handle credentials
carelessly. The gates bound single mistakes; they do not make the
strategy profitable.

## Safety: what installing and running this does and does not do

Audited 26 Dec 2026 against the shipped code:

- **No third-party dependencies.** `pyproject.toml` declares
  `dependencies = []`; `pip install .` builds only this repo's code
  with setuptools. No downloaded script is executed, and this
  tutorial contains no `curl | sh`-style step.
- **No wallet, keys, or orders.** Scan/paper need no credentials.
  The only credential handling in the code is checking whether
  environment variables *exist* for the opt-in auto-trade interface;
  values are never read into logs or sent anywhere, config files
  containing credential-like keys are refused, and the shipped live
  adapter always raises `LiveTradingDisabled` instead of placing an
  order. Auto-trade as shipped is a gated dry-run framework with a
  mock transport; live requests refuse, and there is no signing or
  venue order-placement code in this repo.
- **Network calls are a fixed, documented list**, HTTPS only:
  Polymarket Gamma and Kalshi public APIs (host allowlist enforced
  in `agent/venues.py`; non-allowlisted URLs are refused),
  predict.fun testnet status check, Investing.com public RSS
  (fixed feed URLs only; arbitrary URLs are refused), the public
  ForexFactory calendar feed, and keyless FRED CSV for macro data.
  Requests are rate-limited, time out, and responses are size-capped
  (5 MB) before parsing. No telemetry, no analytics, nothing phones
  home.
- **Files written are local logs only**: the paper ledger
  (`logs/paper_ledger.jsonl`), the forward-test log
  (`logs/forward_test.jsonl`), and a ForexFactory calendar cache.
  Paths are yours to change; nothing is uploaded.
- **Inputs are data, never code.** Calendar/X-noise/fundamental
  files are parsed as JSON/CSV; there is no `eval`, `exec`, pickle,
  or subprocess anywhere in the agent code.
- **What it cannot protect you from:** your own manual trades.
  Signals are unproven; sizing caps limit a single mistake, not a
  losing strategy. Keep real money out until your forward-test log
  earns it.

Found a security issue? See [SECURITY.md](SECURITY.md).

## MCP server (optional)

`mcp_server.py` exposes read-only scan/paper tools to MCP clients
(Claude Desktop, Cursor, any stdio MCP client). Standard library
only, no listener socket, no keys. There is deliberately **no
auto-trade/order tool**: an MCP client cannot place orders through
this server. The exact tools are:

| Tool | What it does |
|---|---|
| `hubal_scan` | Scan sample (`live=false`) or live public Polymarket+Kalshi markets; signals only, no orders |
| `hubal_paper_scan` | Same scan, decisions recorded to the local paper ledger |
| `hubal_backtest` | Sample backtest per venue on labelled synthetic data |
| `hubal_modes` | Explain scan / paper / auto-trade modes and safety gates |

Test it by hand from the repo root:

```bash
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"manual-test","version":"0"}}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  | python3 mcp_server.py
```

Expected: an `initialize` result naming server `hubal-agent`, then a
`tools/list` result with exactly the four tools above.

Client config example (Claude Desktop `claude_desktop_config.json`,
Cursor `mcp.json`, or any client using the same `mcpServers` shape).
Replace the path with the absolute path of your clone; on Windows use
command `py` and a Windows path:

```json
{
  "mcpServers": {
    "hubal-agent": {
      "command": "python3",
      "args": ["/absolute/path/to/hubal-agent/mcp_server.py"]
    }
  }
}
```

Restart the client after editing its config, then ask it to list the
hubal-agent tools. No environment variables or API keys are needed.

## Troubleshooting

- **`python3: command not found` (Windows)** — use `py`, or reinstall
  Python with "Add to PATH" ticked.
- **`SyntaxError` on start** — Python older than 3.10. Upgrade.
- **Live scan prints a venue failure** — that public API is
  unreachable or rate-limiting you. Wait a minute and retry; the
  client already spaces requests 0.5s per host. Do not hammer it.
- **Everything is `SKIP`** — normal. See step 4.
- **`auto-trade refused: ...`** — working as designed. The refusal
  names the gate. This repo ships no order implementation on
  purpose; see [SECURITY.md](SECURITY.md).
- **Investing calendar flag needs a file** — the live calendar page
  returns 403 from some machines and we do not work around it.
  Export/paste the calendar into the example format, or use
  `--forexfactory-calendar live` instead.
- **Paper ledger growing** — local JSONL, git-ignored. Delete or
  rotate it freely.

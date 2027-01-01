# Using Hubal Agent: manual mode, auto mode, and what it does

Install first: [../INSTALL.md](../INSTALL.md) (numbered, every
command verified from a fresh clone). This page explains the three
ways to use the agent and exactly which parts are real vs mock.

Honest status up front: the signal heuristic is **not a proven
edge** (see [EVALUATION-2026-12-26.md](EVALUATION-2026-12-26.md)).
Scan, paper, notifications, decision log, forward-test, race
simulator and MCP are real and tested. Auto-trade is a gated
**dry-run framework with a mock transport**: no venue is connected
for orders in this repo, and live execution requests refuse.

## 1. Manual mode (recommended)

You are the trader; the agent is the analyst.

1. **Scan live markets** (read-only, no keys):

   ```bash
   python3 main.py --live --top 10
   python3 main.py --live --prob-band 0.88 0.98   # favourite band
   ```

2. **Add news context** when a macro release is near:

   ```bash
   python3 main.py --live --forexfactory-calendar live --investing-news
   ```

   High-impact releases trigger a blackout window (-2h to +30min):
   candidates become `SKIP` with a blackout reason code and an
   `ALERT blackout:` line. After the release, buy-the-rumour /
   sell-the-fact logic applies: an in-line fact into a crowded
   market is a contrarian candidate only with cross-confirmation;
   a surprise against the crowd is a skip, never a chase.

3. **Read each candidate**: venue, side, implied probability (market
   price), fair probability (model), edge, suggested stake, reason
   codes. `CONFIRMED_CANDIDATE` / `STRONG_CONFIRMED` mean insider,
   news, macro or crowding signals cross-confirm; without
   confirmation the gate is stricter and sizing smaller. A `SKIP`
   with reasons is a decision, not a failure.

4. **Paper-trade and log decisions** before any real money:

   ```bash
   python3 main.py --live --mode paper
   python3 forward_test.py --live --interval-minutes 15 --scans 96
   ```

   Decisions land in `logs/paper_ledger.jsonl` and
   `logs/forward_test.jsonl`. Score them against resolved markets:
   realised win rate vs the implied probabilities recorded at
   decision time. That log is the only honest evidence the signals
   help you.

5. **Execute by hand, if at all**, on a venue you chose, sized at or
   below the suggested stake (caps: 2% of bankroll per position, 3%
   strong-confirmed, 4% per correlated group, 15% total in the
   aggressive default; moderate/conservative in INSTALL.md step 9).
   There is no drawdown stop or profit target by design, so your
   own discipline is the brake.

## 2. Auto mode: connecting an agentic wallet

"Agentic wallet" here means a **separate, capped wallet/account
that only the agent's transport can touch** — never your main
wallet, never your seed phrase. As shipped, auto mode is dry-run
with a mock transport; the steps below set up everything safely so
that a live transport you write and test yourself plugs into gates
that already bind.

1. **Create a dedicated agent wallet/account** on your venue,
   separate from your main funds. Fund it only with an amount you
   can afford to lose entirely. Set venue-side limits if offered.
   Never reuse a main-wallet seed; prefer a least-privilege API key
   scoped to trading that one account.
2. **Put the key in environment variables only**, in your shell,
   never in config files, code, or git (the loader refuses
   credential-like config keys; a test proves keys cannot reach the
   order log):

   ```bash
   export PREDICTION_MARKET_API_KEY="your-own-key"
   # PREDICTION_MARKET_API_SECRET / _PRIVATE_KEY likewise, if your
   # venue transport needs them
   ```

3. **Set risk limits** in your config file: `bankroll` (the agent
   wallet balance, not your net worth), `max_stake_pct` per trade,
   `max_total_exposure_pct`, `max_daily_loss_pct` daily committed
   cap. Every order is checked against all of them; refusals are
   logged with reasons.
4. **Dry-run first, always.** This is the shipped behaviour:

   ```bash
   python3 main.py --live --mode auto-trade \
     --i-understand-live-risk --confirm-auto-trade
   tail -n 5 logs/order_log.jsonl
   ```

   Without both flags it refuses. Orders passing the gates log as
   `"status": "dry-run", "order_placed": false` via the mock
   transport. Run this for days; audit the order log like fills.
5. **Venue connection status, honestly:**
   - Polymarket / Kalshi: live **market data** connected
     (read-only). Order placement: **not connected** — CLOB/RSA
     signing is account-owner code you implement from
     `examples/custom_adapter.py` and test on paper/testnet first.
   - predict.fun: testnet reachability check only; mainnet history
     needs your free API key. Orders: not connected.
   - Mock transport: connected, sends nothing, proves the gate and
     logging path end to end.
   `--auto-trade-live` therefore refuses as shipped. Going live is
   your code, your keys, your testnet evidence — in that order.
6. **Emergency stop:** `export PREDICTION_MARKET_KILL_SWITCH=1` or
   `touch KILL_SWITCH` in the working directory. Rechecked before
   every order. Ctrl-C stops the process; nothing runs as a daemon
   or restarts itself. Revoke the venue API key for a hard stop.

## 3. What the agent does (functions)

- **Signal scan** (`main.py --live`): Polymarket + Kalshi public
  markets, fair-probability heuristic with venue calibration
  haircuts (88-98% main band), fundamental modifier (insider Form 4
  clusters, news blackout/surprise, FRED macro regime, political
  risk), contrarian crowding layer (buy-the-rumour/sell-the-fact),
  Investing RSS headlines, ForexFactory calendar, X FOMO/noise
  snapshot input. Every adjustment is printed with reason codes.
- **Notifications** (real, tested): `ALERT candidate:` /
  `ALERT blackout:` lines on stdout for every scan, plus an
  optional webhook POST of the same events as JSON:

  ```bash
  python3 main.py --live --webhook-url https://your-relay.example/hook
  ```

  HTTPS only, signal fields only (no keys, no order payloads),
  failures never block decisions. No email/SMS/Telegram/push is
  built in; point the webhook at your own relay for those.
- **Decision log / paper ledger**: every decision with implied,
  fair, edge, stake, action and reason codes, JSONL, local only.
- **Forward-test** (`forward_test.py --live`): scheduled paper
  scans building the auditable record that decides whether signals
  deserve real money.
- **Snapshot recorder** (`record_snapshots.py`): appends live
  Polymarket prices to `logs/polymarket_snapshots.jsonl`, one row per
  market per scan. Closed markets only show settled 1/0, so this is
  how a real entry price gets saved. `yes_price` is Gamma's displayed
  price, not a fill; `spread` is recorded next to it. The backtests do
  not read this file yet.

  ```bash
  python3 record_snapshots.py --interval-minutes 60 --scans 24
  ```

- **Race simulator** (`examples/race_demo.py`, `agent/race.py`):
  paper trading races, 0.1% fees, MPPM gamma=10, no stop/target.
- **Backtests**: flat $10 calibration reports and non-flat
  agent-stake reports, kept separate in the README; both
  negative-to-breakeven after costs so far. No slop.
- **MCP server** (`mcp_server.py`): read-only tools for MCP clients
  (`hubal_scan`, `hubal_paper_scan`, `hubal_backtest`, `hubal_modes`);
  deliberately no auto-trade/order tool. Install + client JSON config:
  [../INSTALL.md](../INSTALL.md#mcp-server-optional).
- **Safety gates**: default OFF auto-trade, typed confirmation,
  dry-run first, stake/exposure/daily caps, kill switch, order log,
  host-allowlisted HTTPS data feeds, zero dependencies, no
  telemetry. Full audit: [../INSTALL.md](../INSTALL.md#safety-what-installing-and-running-this-does-and-does-not-do)
  and [../SECURITY.md](../SECURITY.md).

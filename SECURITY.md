# Security

## Model

This agent is **read-only by default**. It scans public prediction
markets and prints signals (`--mode scan`), or records them to a local
paper ledger (`--mode paper`). No order-placement code ships in this
repository.

`--mode auto-trade` is opt-in and **dry-run by default**: the shipped
transport is a mock that records order intents to a local order log
and sends nothing. It refuses to run unless **all** of these hold:

1. `--mode auto-trade`, `--i-understand-live-risk` and
   `--confirm-auto-trade` (or `HUBAL_AUTO_TRADE_CONFIRM=1`) are
   passed explicitly
2. risk limits validate and bind on every order (per-trade stake
   cap, session total-exposure cap, daily committed cap)
3. the kill switch is not engaged
   (`PREDICTION_MARKET_KILL_SWITCH=1` or a `KILL_SWITCH` file in cwd),
   rechecked per order
4. for live execution, the user has implemented a venue transport
   themselves (see `examples/custom_adapter.py`) with their **own**
   credentials in environment variables — values are never read into
   logs, config files, or this repo (tested). As shipped,
   `--auto-trade-live` refuses: no venue is connected for orders.

## What is protected

- **No secrets in the repo.** `.gitignore` covers `.env*`, `*.key`,
  `*.pem`, `*secret*`, credential JSON and the kill-switch file.
  `.env.example` contains variable names only. Config files that
  contain credential-like keys are rejected at load time.
- **No shipped order path.** Strategy code produces decisions;
  execution is dry-run/mock unless a user writes their own live
  transport. Every auto-trade order or refusal is order-logged.
- **Untrusted market data.** Public API responses are treated as
  hostile input: HTTPS-only fixed host allowlist, 5 MB response cap,
  request timeout, per-host rate limiting (0.5 s minimum interval),
  numeric validation (finite, in-range), string truncation, malformed
  rows skipped.
- **Input validation.** CLI/config values are range-checked; unknown
  config keys are rejected so a typo cannot silently drop a risk limit.
- **Dependencies: Python standard library only.** Nothing to install,
  no supply-chain surface beyond Python itself. Audit with:
  `grep -R "^import\\|^from" agent/ main.py`
- **Paper ledger is local.** `logs/*.jsonl` is git-ignored.

## What is NOT protected

- If you implement a live adapter, **your** key handling, venue API
  signing, and account security are your responsibility. Use a
  dedicated, least-privilege API key, never your main wallet seed.
- Market prices can be manipulated on thin venues; liquidity/spread
  limits reduce but do not remove that risk.
- The fair-probability heuristic is unproven. Security of funds in
  auto-trade mode is bounded by risk limits, not by edge.

## Reporting

Found a security issue? Open a GitHub issue without exploit details
against live venues, or contact the maintainer via the repo profile.
Never post credentials, private keys, or live order payloads.

## Verification record

Fresh-clone install, agentic-wallet dry-run connect (no order sent,
no funds moved), the 26 Dec 2026 security audit (132/132 tests), and
the MCP server check are recorded in
[docs/VERIFICATION.md](docs/VERIFICATION.md).

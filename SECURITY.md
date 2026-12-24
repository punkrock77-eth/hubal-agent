# Security

## Model

This agent is **read-only by default**. It scans public prediction
markets and prints signals (`--mode scan`), or records them to a local
paper ledger (`--mode paper`). No order-placement code ships in this
repository.

`--mode auto-trade` is an opt-in interface, not a feature that trades
for you. It refuses to run unless **all** of these hold:

1. `--mode auto-trade` and `--i-understand-live-risk` are passed explicitly
2. the user's **own** venue credentials exist in environment variables
   (`PREDICTION_MARKET_API_KEY`, `PREDICTION_MARKET_API_SECRET`,
   `PREDICTION_MARKET_PRIVATE_KEY`) — presence is checked, values are
   never read into logs, config files, or this repo
3. risk limits validate (per-market stake cap, total exposure cap,
   daily-loss cap, liquidity/spread floors, probability band)
4. the kill switch is not engaged
   (`PREDICTION_MARKET_KILL_SWITCH=1` or a `KILL_SWITCH` file in cwd)
5. the user has implemented a venue adapter subclass themselves
   (see `examples/custom_adapter.py`) — the shipped adapter raises
   `LiveTradingDisabled` instead of placing orders

## What is protected

- **No secrets in the repo.** `.gitignore` covers `.env*`, `*.key`,
  `*.pem`, `*secret*`, credential JSON and the kill-switch file.
  `.env.example` contains variable names only. Config files that
  contain credential-like keys are rejected at load time.
- **No order path.** Strategy code produces decisions; execution is a
  dry-run adapter unless a user writes their own live adapter.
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

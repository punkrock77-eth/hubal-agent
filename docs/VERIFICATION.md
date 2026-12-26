# Verification record — 26 Dec 2026

What was actually run and observed on 26 Dec 2026, at audited commit
`55053d1` ("Security audit: remove curl subprocess + personal helper
path, allowlist backtest fetches, regression tests"). This file records
proven checks only; anything not listed here was not verified that day.

## Fresh-clone install

- Cloned `punkrock77-eth/hubal-agent` fresh and followed
  [INSTALL.md](../INSTALL.md) exactly, including `pip install .` in a
  clean venv. A real bug was found this way (the pip-installed CLI
  crashed because sample data was not packaged), fixed by moving the
  sample into `agent/data/`, and re-verified from the clean venv.
- Test suite at that point: **130/130 tests pass** from the fresh clone.

## Agentic-wallet dry-run connect

- Connected the project's existing agent wallet read-only (public
  address and balance only; balance was 0 on Base and Ethereum at
  check time, BNB balance check timed out).
- Ran auto-trade in dry-run/mock mode: one Polymarket candidate
  (stake $4.89) was recorded with `status: dry-run`,
  `order_placed: false`, mock transport.
- **No order was sent and no funds moved.** No key was displayed,
  logged, or committed. A real-venue test would require a deposit;
  none was made.

## Security audit

- Full active audit of the repo at `55053d1`: secret-pattern grep over
  tracked files and commit history (zero findings), order/wallet
  paths, network host allowlist, subprocess/eval/exec (removed from
  shipped code, regression-tested), dependencies (zero runtime
  dependencies), auto-trade default-off / dry-run / kill switch /
  stake caps / live-mode refusal (all covered by tests), key values
  never logged (tested).
- Test suite after the audit fixes: **132/132 tests pass** from a
  fresh clone. Working tree clean, no stale `predicted.gg`
  references, README/docs numbers in sync with the 88–98% band
  machine reports, internal links checked.

## MCP server

- `mcp_server.py` verified live over stdio on 26 Dec 2026:
  `initialize` returns protocol `2024-11-05`, server
  `hubal-agent 0.2.0`; `tools/list` returns exactly four tools —
  `hubal_scan`, `hubal_paper_scan`, `hubal_backtest`, `hubal_modes`;
  `tools/call hubal_modes` answers correctly. There is deliberately
  **no auto-trade/order tool** in MCP.
- Tutorial and client config: [INSTALL.md](../INSTALL.md#mcp-server-optional).

## Limits of this record

- Verification is a point-in-time record for the commit above, not a
  guarantee for later commits; rerun the test suite after updating.
- Edge remains unproven (see
  [EVALUATION-2026-12-26.md](EVALUATION-2026-12-26.md)). Nothing here
  is evidence the strategy makes money.

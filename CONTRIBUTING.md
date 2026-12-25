# Contributing to Hubal Agent

Hubal Agent is open source (MIT) and contributions are welcome. It is a
small, standard-library-only Python project, so getting started is
just: clone, run, test.

```bash
git clone https://github.com/punkrock77-eth/hubal-agent
cd hubal-agent
python3 main.py
python3 -m unittest discover -s tests -v
```

## Ground rules

- **No secrets, ever.** No API keys, private keys, seed phrases or
  account data in code, issues, PRs, tests or screenshots. Credentials
  are environment-only and belong to each user.
- **Read-only by default stays.** New venue clients must be public,
  unauthenticated and read-only unless a maintainer agrees otherwise.
  Auto-trade adapters are user-implemented; do not add order code that
  can fire without the existing opt-in gates (explicit mode, risk
  acknowledgement, env credentials, risk limits, kill switch).
- **Honest numbers.** Backtest or calibration claims must state data
  source, date range, sample size, entry-price method, fees/slippage
  assumptions, and what was counted unusable. No invented prices, no
  cherry-picked windows without saying so.
- **Standard library only** unless there is a strong, discussed reason.
  Every dependency is supply-chain surface.
- **Tests with changes.** Strategy, config, execution-gate or venue
  parsing changes need a unittest. Run the full suite before opening a PR.
- **Plain voice.** Docs and comments: specific, verifiable, honest
  about limits. No marketing claims about profitability.

## Good first issues

Good places to start (open an issue first so work is not duplicated):

- Add a recorded-snapshot recorder so Polymarket backtests can use real
  entry prices instead of settled 1/0
- Calibration table output (bucketed expected vs realised win rate)
  as CSV/JSON from `agent/backtest.py`
- More venue parsing tests with recorded public API fixtures
- `--watch` mode for scan with a polite refresh interval and rate limits
- Docs: translate README, add a worked EV/Kelly example with real numbers
- Paper-ledger summary command (open paper positions, realised paper PnL)

Labelled `good first issue` issues in the tracker are the current list;
the notes above are standing ideas if the label queue is empty.

## Pull requests

Small, focused PRs merge fastest. Explain what changed, why, and how
you tested it. If a change touches risk limits, execution gates or
credential handling, say so explicitly in the PR description - those
get extra review.

## Tests and lint

The merge gate today is the standard-library test suite:

```bash
python3 -m unittest discover -s tests -v
```

There is no configured linter or formatter in this repo yet (no Ruff,
Black or flake8 config in `pyproject.toml`). That is a known gap, not a
claim of lint-clean code. If you run a linter locally, say which one and
what it reported in the PR; do not add a lint dependency or a large
reformat in the same PR as a behaviour change.

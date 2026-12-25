# Hubal paper scoring ledger — template + scoring rules

Template: `paper-scoring-ledger-template.csv`. Source rows come from
`logs/paper_ledger.jsonl` (append-only decisions); this ledger adds the
resolution/scoring columns the JSONL does not carry. Paper only — no
orders, no spend; the shipped adapter still refuses live execution.

## Fill rules

- **At entry (from paper ledger):** ts_utc, venue, market_id, question,
  side, implied_at_entry, fair_at_entry, edge, stake_paper (post
  basket-cap; 0 if demoted, with `basket_capped=yes`), binding_constraint
  from the reason string. Freeze fair/implied — never edit after entry.
- **At resolution:** closing_implied (last price before settlement, if
  observable — blank if not, never invented), resolved_side, won (yes/no),
  pnl_paper = stake×(1/implied − 1) if won else −stake,
  brier = (fair_side − outcome)² where fair_side is fair for YES,
  1−fair for NO, outcome 1 if the chosen side won else 0.
- One row per market per scan decision that was PAPER_BUY or basket-capped;
  repeated scans of the same market are separate rows but flagged in notes
  (they are not independent samples).

## Scoring (resolved rows only)

- Bucket by implied_at_entry, with the 0.79–0.97 favourite band split
  0.79–0.85 / 0.85–0.91 / 0.91–0.97. Per bucket: n, mean fair_side,
  realised win rate (Wilson 95% interval), mean implied, mean Brier,
  total pnl_paper, ROI on staked.
- **n < 30 per bucket → "not enough data", no calibration verdict.**
  At price 0.97 a single loss wipes ~32 wins: judge the top bucket on
  Brier + Wilson lower bound vs implied, never on win count alone.
- Calibration = realised ≈ mean fair_side. Value = realised > mean
  implied after the interval. CLV check where closing_implied exists:
  mean (closing − entry) for the chosen side; negative CLV with positive
  PnL is luck until proven otherwise.

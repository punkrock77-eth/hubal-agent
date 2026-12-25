# Hubal sizing alignment + basket cap design (25 Dec 2026)

Paper/scan only. The shipped live adapter still refuses orders
(`agent/execution.py`, test `test_shipped_live_adapter_never_places_order`).
Nothing here enables live trading or changes any stake amount.

## The misalignment found

`decide()` sized `stake = min(bankroll * kf / 2, bankroll * 0.02)` with
`kf = min(kelly, kelly_cap=0.25)`. Half-Kelly stake % is `kf/2`, so the
2% per-market cap binds whenever raw Kelly > 0.04 — which is nearly
always at the 0.03 minimum edge (e.g. fair 0.53 vs price 0.50 → Kelly
0.06; fair 0.93 vs 0.90 → Kelly 0.30). Result: sizing was effectively
**flat 2%**, while the README described half-Kelly, and `kelly_cap=0.25`
was a dead parameter that could never bind.

## Alignment applied (stake-identical)

- `kelly_cap` default is now `None` → derived as `2 * max_stake_pct`
  (0.04 at defaults), the largest cap that can bind under half-Kelly.
  Explicit `kelly_cap` still honoured. Test
  `test_derived_kelly_cap_stake_identical_to_old` proves stakes are
  unchanged vs the old 0.25 default across prices 0.10–0.97.
- Every PAPER_BUY reason now logs `kelly_cap=…` and
  `binding=half-Kelly|per-market cap`, so the ledger shows which
  constraint actually sized the trade.

## Proposal (needs owner decision, not applied)

If sizing should genuinely vary with edge instead of flat-at-cap, pick
one — each changes stakes, so none was applied silently:

| Option | Rule | Effect at defaults |
|---|---|---|
| A. Honest flat | stake = 2% whenever edge ≥ min | Same as today, simpler story; Kelly code removed |
| B. Quarter-Kelly | stake = min(bankroll*kf/4, 2%) | Cap binds only when Kelly > 0.08; small edges size smaller |
| C. Lower cap | half-Kelly, cap 1% | Halves max loss per market; basket cap then allows 10 markets |

Recommendation: **B** if the 79–97% band calibration ever proves out
(sizing should shrink when the edge estimate is weakest); A until then
is the honest description of current behaviour. Do not raise the 2% cap
to "let Kelly breathe" — at price 0.97 one loss wipes ~32 wins.

## Basket cap design (applied)

- Single implementation `agent.strategy.apply_basket_cap(decisions,
  bankroll, max_total_exposure_pct)`: decisions in edge-desc order keep
  stake until cumulative stake would exceed `bankroll *
  max_total_exposure_pct` (default 10%); excess PAPER_BUY → SKIP,
  stake 0, explicit `basket cap …` reason.
- Wired into **both** entry paths over the full decision list (ledger
  included): CLI `main.py` (previously inline, top-N only, ledger still
  recorded uncapped stakes) and MCP `mcp_server.py` (previously no cap
  at all). Paper ledger now records what the cap allowed.
- Backtest (`agent/backtest.py`) is sequential single-position equity,
  no simultaneous basket — cap N/A there, noted not faked.
- Known limit: cap is per scan, not across scans/days; repeated paper
  scans can re-stake the same market. Cross-scan exposure needs the
  scoring ledger below (open-position tracking) before any live step.

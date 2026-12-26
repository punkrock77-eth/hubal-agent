# Fundamental modifier + contrarian layer

Added 26 Dec 2026. Hubal's price heuristic starts from the market's
implied probability, which is usually well calibrated (see the
backtests). The fundamental layer does not replace that. It is a
bounded modifier built from public data — insider trades, high-impact
news, macro regime, political event risk — and its main job is
contrarian discipline:

> When a market is crowded into YES on rumour and expectation, the
> price has usually already paid for the good news. If fundamentals
> point the other way, Hubal may take the opposite side. If
> fundamentals agree with the crowd, it
> may follow, but at reduced size, because the entry is expensive.

No edge is claimed for any of this. Nothing here has been backtested
on prediction markets; the weights and caps below are judgement,
chosen conservative, and every adjustment is logged in the decision
reasons.

## Hard caps

- Probability shift from fundamentals: at most **±5pp**
  (`MAX_PROB_SHIFT`), plus at most **±3pp** extra from the contrarian
  layer (`MAX_CONTRARIAN_SHIFT`).
- Stake multiplier: **0 to 1.0** (an unproven modifier may cut size,
  never raise it above base), and the basket / correlation-group
  / daily-loss caps still apply afterwards.
- A blackout (high-impact news window, unresolved severe political
  event, or a fact surprise against the crowd) forces SKIP.
- The modifier never creates a trade on its own: the strategy still
  needs edge after all shifts, plus liquidity and spread guards.

## Orientation (read this before using it)

Scores are signed for a **risk-on YES** market (YES = the underlying
rises / risk assets do well). The caller declares how YES maps:

```bash
python3 main.py --live --fundamentals inputs.json --orientation 1   # YES = risk-on
python3 main.py --live --fundamentals inputs.json --orientation -1  # YES = risk-off
python3 main.py --live --fundamentals inputs.json                   # 0 = unknown (default)
```

With orientation 0 (default) only blackouts and size cuts apply —
never a probability shift, never a contrarian flag — because the
score cannot be signed in YES terms. A wrong orientation flips every
signal, so when in doubt leave it at 0.

## Components

### Insider trades (`insider_signal`, `parse_form4_xml`)

SEC Form 4 open-market transactions only (code P buy / S sell;
awards, exercises and gifts are ignored). Cluster buying — two or
more distinct insiders buying inside 90 days — scores strongest; a
lone buy is weaker; selling is down-weighted ×0.5 because insiders
sell for diversification and tax reasons that carry little signal.
Dollar size enters via log10 so size matters without dominating.
`parse_form4_xml` reads a real EDGAR ownership document (fixture-
tested); EDGAR itself is reachable keyless, but there is no bundled
live Form 4 fetcher yet — supply trades in the JSON input.

### High-impact news (`decide_news` state machine)

User-supplied calendar (CPI, NFP, FOMC/rate, unemployment, …): there
is no free, reliable, keyless calendar API to depend on, so the
calendar is an input, not a fetch. Execution is an explicit state
machine with auditable reason codes (full table in
docs/ARCHITECTURE.md):

- **PRE_NEWS** (release within 72h): crowded + diverging
  fundamentals + cross-confirmation flags a contrarian candidate;
  fundamentals agreeing with the crowd means FOLLOW_SMALL; anything
  else REDUCE. News/rumour alone never flags contrarian.
- **BLACKOUT** (-2h..+0.5h, high impact): SKIP, size 0. Prices gap
  and spreads lie in that window.
- **FACT** (+0.5h..4h): in-line print (|z| ≤ 0.5) into a crowded
  market is sell-the-fact territory — a contrarian candidate
  against the crowd (`SELL_THE_FACT`) only with cross-confirmation,
  otherwise REDUCE; surprise against the crowd SKIPs during price
  discovery; surprise
  with the crowd is FOLLOW_SMALL, never chase; a missing actual
  SKIPs rather than trading blind.
- **POST_FACT** (4h..24h): same classification, shifts decay with an
  8h half-life. After 24h the news is stale and neutral.
- **Surprise z**: actual vs consensus over a per-release scale
  (CPI 0.1pp, NFP 50k, FOMC 0.25pp, unemployment 0.1pp, claims 15k,
  GDP 0.5pp, PMI 1.0) unless the event carries its own
  `surprise_scale`. Sign convention: hot CPI / strong payrolls are
  risk-off; see `NEWS_TYPES`.
- **Cross-confirmation**: insider cluster, macro regime, or extreme
  crowding must support a contrarian flag; strong insider-vs-macro
  conflict SKIPs. Every decision logs a structured row (state, z,
  action, size, codes) to the paper ledger.

### Macro regime (`macro_signal`, `fetch_fred`)

Risk-on/risk-off background from FRED, fetched live as keyless CSV
(`--fundamentals-live-macro`; verified working 26 Dec 2026):
VIX level, 10y−2y yield curve, broad dollar 1-month change, high-yield
credit spread. Missing components are skipped, never invented. This
is regime context, not a timing signal.

### Political event risk (`political_signal`)

Elections, tariffs, shutdowns, geopolitics: treated as variance, not
direction. An unresolved severity ≥4 event inside its window blacks
out new entries; lesser events cut size (×0.85/×0.70/×0.55 for
severity 1/2/3). It never shifts probability — Hubal does not guess
political outcomes. Events are user-supplied JSON.

## Contrarian layer (`crowding_signal`, `assess_contrarian`)

**Crowding detector**: extreme price (extremity starts at 0.75/0.25)
+ 24h momentum with the crowd + volume surge + open-interest surge +
one-sided sentiment, weighted; score ≥ 0.55 with nonzero extremity =
crowded. Crowding inputs beyond price come from the optional `crowd`
section of the JSON input; absent inputs do not contribute.

**Divergence**: crowd direction vs fundamental score in YES terms.

| Situation | Action |
|---|---|
| Crowded YES, fundamentals strongly negative (divergence ≥ 0.35) | **Contrarian candidate NO**: extra shift against YES (≤3pp), size ×0.75 |
| Crowded NO, fundamentals strongly positive | Contrarian candidate YES, mirror rules |
| Crowded, fundamentals agree | Follow at **half size**, no extra shift — price already expensive |
| Crowded, fundamentals neutral | Size ×0.75 for crowding risk |
| Fact in line with rumour | Neutral: no shift, no candidate, size cut only (×0.5 crowded / ×0.75 not) |
| Fact surprise **against** the crowd | **Skip** — do not fight fresh momentum during price discovery |
| Fact surprise **with** the crowd | Do not chase: size ×0.50 |
| Not crowded | No contrarian action |

The liquidity/spread guards and all exposure caps still apply to a
contrarian candidate; a crowded illiquid market is still skipped.

## Input format

See `examples/fundamentals.example.json` (illustrative fixture data,
labelled as such — not live readings). Sections: `insider_trades`,
`news_events`, `macro`, `political_events`, `crowd`. All optional.

## Honest limits

- **Unproven.** Insider cluster buying and macro regime are documented
  regularities in equity research; transferring them to prediction
  markets is a hypothesis. The crowding half was backtested 26 Dec
  2026 on real resolved markets (Kalshi 2021-22 + 2026, Polymarket
  2023/2024/2025/2026, Opinion 2025-26; see BACKTEST-CONTRARIAN.md):
  fading every crowded market without a fundamental filter loses
  heavily almost everywhere — the crowded side is usually right.
  The fundamental divergence filter itself could not be backtested:
  no clean historical dataset joins Form 4 / calendar / political
  timestamps to these markets, and macro is not orientable across
  generic questions. Until that dataset exists this layer is risk
  discipline, not alpha.
- Crowding inputs (volume/OI surge, sentiment) depend on what the
  user supplies; the detector is only as honest as its inputs.
- The news calendar and political events are manual inputs and can
  be stale or wrong. The blackout only protects against events you
  listed.
- Paper/scan only, as everywhere in this repo: the shipped live
  adapter still refuses orders.

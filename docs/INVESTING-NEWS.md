# Investing.com macro news + X noise inputs

Added 26 Dec 2026. Two new context inputs for the news decision
engine, with the access limits stated plainly.

## Investing.com: what is live, what is input

Verified live from this machine on 26 Dec 2026:

- **Live:** the public RSS feeds answer without login (HTTP 200):
  economy (`rss/news_14.rss`), all news, forex, commodities,
  stocks, crypto. `--investing-news` fetches the economy feed once
  per run. Headlines become a bounded keyword regime score
  (risk-off vs risk-on macro language, age-decayed, weighted mean
  so volume alone cannot push it extreme). That score may
  cross-confirm a news decision like the macro regime does; it
  never creates one alone and never shifts probability by itself.
  Feed timestamps carry no timezone and are treated as UTC.
- **Not live:** the economic-calendar page and `api.investing.com`
  answer HTTP 403 (Cloudflare) to this machine. We do not work
  around that — no login, no paywall/captcha bypass, no header
  games. `fetch_investing_calendar()` exists and raises with that
  fact; it is not used by the CLI.

The calendar therefore enters as structured input you paste or
export, in Investing's own shape:

```bash
python3 main.py --live --orientation 1 \
  --investing-calendar examples/investing_calendar.example.json
```

Accepted files: `.json` / `.csv` rows (`event, datetime, impact,
actual, forecast, previous, currency`) or a calendar `.html` page
you saved in your own browser. Event names map to the kinds the
state machine knows (Core CPI, CPI, PPI, Nonfarm Payrolls,
Unemployment Rate, Initial Jobless Claims, Fed Interest Rate
Decision, GDP, Retail Sales, PMI); values parse Investing units
(`0.2%`, `180K`, commas); impact accepts high/medium/low, 3/2/1,
or bull-icon counts. From there it is the existing machine:
high impact = blackout window, actual vs forecast = surprise z
(per-release scales, converted when values arrive in raw units),
PRE_NEWS / FACT / POST_FACT with cross-confirmation and
sell-the-fact on an in-line print into a crowd. The example file
is a labelled format sample, not live data. Refresh = re-export
the calendar and re-run; nothing here polls Investing.

No historical Investing calendar series is available cleanly, so
no backtest was rerun on it. The divergence filter remains
unproven; this is execution discipline, not alpha.

## X noise / FOMO: structured input only

X blocks this machine's browser, there is no free official API
tier we can use, and the user's X account is never held or used
by this agent. So nothing logs into X, scrapes X, or bypasses
anything. FOMO enters as a snapshot JSON you supply from whatever
source you control:

```bash
python3 main.py --live --orientation 1 \
  --x-noise examples/x_noise.example.json
```

```json
{"mentions_1h": 4200, "mentions_baseline_1h": 900,
 "sentiment": 0.8, "influencer_posts": 3,
 "timestamp": "2026-12-26T01:00:00Z"}
```

`agent/x_noise.py` turns that into a bounded FOMO score: mention
surge vs baseline (log-scaled, saturates near 8x), amplified by
influencer posts, signed by sentiment toward YES; snapshots older
than 6h are ignored. Integration rules:

- FOMO aligned with the price side raises the crowding score
  (+0.25 x |FOMO|, can tip a market into CROWDED). Extreme FOMO
  into a crowded market with diverging, cross-confirmed
  fundamentals is contrarian fuel, same as any crowding.
- FOMO is the crowd measured, so it **never confirms** a
  contrarian flag and never creates a trade.
- Extreme FOMO with no news/fundamental event = REDUCE
  (`X_FOMO_NOISE`): noise without fundamentals cuts size.

The example snapshot is a labelled fixture, not live X data.

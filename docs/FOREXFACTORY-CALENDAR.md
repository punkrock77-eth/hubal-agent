# ForexFactory economic calendar

Live source (verified 26 Dec 2026): the public JSON feed at
`https://nfs.faireconomy.media/ff_calendar_thisweek.json` answers
without login. Rows carry `title`, `country` (currency), `date`
(ISO with offset), `impact` (High/Medium/Low/Holiday), `forecast`
and `previous`. `ff_calendar_nextweek.json` answered 404 at check
time, so only this week is fetched. Fetches are cached on disk
(`logs/ff_calendar_cache.json`, 6h TTL) — scans do not hammer it.

Limits, stated plainly:

- The feed has **no `actual` field**. Live rows therefore drive
  PRE_NEWS/BLACKOUT timing; after a release with no actual, the
  state machine SKIPs instead of inventing a surprise. Surprise
  (actual vs forecast) works when a saved/exported row supplies
  `actual`.
- Holiday rows are dropped; they are market-closed notices.
- One week of horizon. Events beyond Sunday are invisible until
  the feed rolls.

Usage:

```
python3 main.py --forexfactory-calendar          # live (cached)
python3 main.py --forexfactory-calendar feed.json  # saved feed
```

Events enter the same news state machine as Investing calendar
input: impact maps to blackout/size, buy-the-rumour/sell-the-fact
stays, aggressive profile is default, no drawdown stop, no
profit target. Paper only; no edge is claimed, and this calendar
has not been backtested (no clean historical series).

"""ForexFactory economic calendar adapter: live public JSON feed.

Access reality (verified live 26 Dec 2026 from this machine): the
public calendar feed at nfs.faireconomy.media answers without login
(HTTP 200), e.g. ff_calendar_thisweek.json -- a list of rows with
title, country (currency), date (ISO with offset), impact
(High/Medium/Low/Holiday), forecast and previous. The feed carries
no "actual" field, so surprise (actual vs forecast) only exists
when a row supplies one (saved/exported input); live rows drive
PRE_NEWS/BLACKOUT timing and, after release with no actual, the
state machine's no-actual SKIP rather than an invented surprise.
ff_calendar_nextweek.json answered 404 at check time; only
thisweek is fetched. One polite request per fetch, cached on disk
with a timestamp (default TTL 6h) so scans do not hammer it.

Events enter the same news state machine as every other calendar:
impact maps to blackout/size, sell-the-fact stays, aggressive
profile is default, no drawdown stop or profit target. Paper
only; no edge is claimed. See docs/FOREXFACTORY-CALENDAR.md.
"""
import json
import pathlib
import time
import urllib.request

from .investing import calendar_row_to_event

FEED_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
MAX_RESPONSE_BYTES = 5_000_000
USER_AGENT = "hubal-agent research (github.com/punkrock77-eth/hubal-agent)"
DEFAULT_CACHE = pathlib.Path("logs/ff_calendar_cache.json")
DEFAULT_TTL_SECONDS = 6 * 3600


def parse_ff_rows(rows):
    """Feed rows -> [NewsEvent]. Holiday rows are dropped (market
    closed notices, not releases); impact/currency/title/date map
    through the shared calendar row parser."""
    if not isinstance(rows, list):
        raise ValueError("forexfactory feed must be a list of rows")
    events = []
    for row in rows:
        if str(row.get("impact", "")).strip().lower() == "holiday":
            continue
        events.append(calendar_row_to_event(row))
    return events


def parse_ff_json(text):
    return parse_ff_rows(json.loads(text))


def fetch_ff_calendar(cache_path=DEFAULT_CACHE,
                      ttl_seconds=DEFAULT_TTL_SECONDS, now=None):
    """Live feed with on-disk cache. Returns (events, source) where
    source is "live" or "cache:<age_seconds>"."""
    now = time.time() if now is None else now
    cache_path = pathlib.Path(cache_path)
    if cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text())
            age = now - float(cached["fetched_at"])
            if age < ttl_seconds:
                return parse_ff_rows(cached["rows"]), f"cache:{int(age)}s"
        except (ValueError, KeyError, TypeError):
            pass
    req = urllib.request.Request(FEED_URL,
                                 headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        body = resp.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            raise ValueError("ForexFactory feed too large; refusing")
        rows = json.loads(body.decode("utf-8"))
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(
        {"fetched_at": now, "url": FEED_URL, "rows": rows}))
    return parse_ff_rows(rows), "live"


def load_ff_file(path):
    return parse_ff_json(pathlib.Path(path).read_text())

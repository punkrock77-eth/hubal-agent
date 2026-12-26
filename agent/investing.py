"""Investing.com macro news adapter: live RSS headlines, calendar input.

Access reality (verified live 26 Dec 2026 from this machine):
- The public RSS feeds answer without login (HTTP 200), e.g.
  https://www.investing.com/rss/news_14.rss ("Economy News").
  fetch_investing_rss() reads those, one polite request per call.
- The economic-calendar HTML page and the api.investing.com chart API
  answer HTTP 403 (Cloudflare) to this machine. We do not bypass
  that: no login, no paywall/captcha circumvention, no header games.
  The calendar therefore enters as structured input the user pastes
  or exports (JSON/CSV rows, or saved calendar HTML), parsed by
  parse_calendar_rows / parse_calendar_csv / parse_calendar_html
  into the same NewsEvent objects the news state machine already
  consumes. Fixtures in examples/ are labelled samples of that
  format, not live data.

Headlines are regime context, not a direction oracle: a bounded
keyword score (risk-off vs risk-on macro language, decayed by age)
that may cross-confirm a news decision, never create one alone.
Calendar events drive the state machine exactly like hand-written
news_events: impact maps to blackout/size, actual vs forecast is
the surprise. No edge is claimed; see docs/INVESTING-NEWS.md.
"""
import csv
import io
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from html import unescape

from .fundamentals import NewsEvent, _clamp, _parse_dt

RSS_FEEDS = {
    "economy": "https://www.investing.com/rss/news_14.rss",
    "all": "https://www.investing.com/rss/news.rss",
    "forex": "https://www.investing.com/rss/news_1.rss",
    "commodities": "https://www.investing.com/rss/news_11.rss",
    "stocks": "https://www.investing.com/rss/news_25.rss",
    "crypto": "https://www.investing.com/rss/news_301.rss",
}
CALENDAR_URL = "https://www.investing.com/economic-calendar/"
MAX_RESPONSE_BYTES = 5_000_000
USER_AGENT = "hubal-agent research (github.com/punkrock77-eth/hubal-agent)"

# Investing calendar event names -> news kinds the state machine
# knows (signs live in fundamentals.NEWS_TYPES). Order matters:
# "Core CPI" must win over "CPI", "Nonfarm" over "Employment".
EVENT_KIND_PATTERNS = [
    ("core_cpi", r"core\s+(cpi|consumer price)"),
    ("cpi", r"\bcpi\b|consumer price index"),
    ("ppi", r"\bppi\b|producer price"),
    ("nfp", r"nonfarm|non-farm"),
    ("unemployment", r"unemployment rate"),
    ("jobless_claims", r"initial jobless claims|jobless claims"),
    ("fomc_rate", r"fed(eral reserve)?\s+(interest rate|funds rate)|"
                  r"fomc.*(rate|decision)|interest rate decision"),
    ("gdp", r"\bgdp\b|gross domestic product"),
    ("retail_sales", r"retail sales"),
    ("pmi", r"\bpmi\b|purchasing managers"),
    ("payrolls", r"payrolls|employment change"),
]


def event_kind(name):
    text = str(name).lower()
    for kind, pattern in EVENT_KIND_PATTERNS:
        if re.search(pattern, text):
            return kind
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")[:32] or "unknown"


def parse_value(raw):
    """Investing-style value -> float or None. Handles %, K/M/B/T
    suffixes, thousands commas, parentheses negatives, blanks."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw)
    text = str(raw).strip().replace(",", "").replace("%", "")
    if text in ("", "-", "--", "—"):
        return None
    mult = 1.0
    if text[-1:].upper() in "KMBT":
        mult = {"K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}[text[-1].upper()]
        text = text[:-1]
    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()")
    try:
        value = float(text) * mult
    except ValueError:
        return None
    return -value if negative else value


def _impact(raw):
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return "high" if raw >= 3 else "medium" if raw == 2 else "low"
    text = str(raw or "").strip().lower()
    if text in ("high", "3", "★★★", "bull3"):
        return "high"
    if text in ("medium", "moderate", "2", "★★", "bull2"):
        return "medium"
    if text in ("low", "1", "★", "bull1"):
        return "low"
    # Bull-icon counts embedded in class names, e.g. "grayFullBullishIcon"
    count = text.count("fullbull") or text.count("★")
    if count:
        return "high" if count >= 3 else "medium" if count == 2 else "low"
    return "medium"


def _scale_for(kind, actual, forecast):
    """NFP-style values arrive in thousands already scaled by K
    (e.g. 180K -> 180000); RELEASE_SCALES expects thousands. Convert
    the surprise scale to the units the values actually carry."""
    from .fundamentals import RELEASE_SCALES
    base = RELEASE_SCALES.get(kind)
    if base is None:
        return None
    ref = max(abs(actual or 0), abs(forecast or 0))
    if kind in ("nfp", "payrolls", "jobless_claims") and ref >= 10000:
        return base * 1000.0
    return base


def calendar_row_to_event(row):
    """One calendar row dict -> NewsEvent. Accepted keys (Investing
    naming first): event/name, date/release_at/datetime, actual,
    forecast/consensus, previous, impact/importance, currency.
    Raises ValueError on a row without event name or datetime."""
    if not isinstance(row, dict):
        raise ValueError("calendar row must be an object")
    name = row.get("event") or row.get("name") or row.get("title")
    when = (row.get("release_at") or row.get("datetime")
            or row.get("date") or row.get("time"))
    if not name or not when:
        raise ValueError(f"calendar row needs event + datetime: {row!r}")
    kind = event_kind(name)
    actual = parse_value(row.get("actual"))
    forecast = parse_value(row.get("forecast", row.get("consensus")))
    return NewsEvent(
        kind=kind, release_at=_parse_dt(when).isoformat(),
        impact=_impact(row.get("impact", row.get("importance"))),
        actual=actual, consensus=forecast,
        surprise_scale=_scale_for(kind, actual, forecast))


def parse_calendar_rows(rows):
    """List of row dicts (JSON paste/export) -> [NewsEvent]."""
    if not isinstance(rows, list):
        raise ValueError("calendar input must be a list of rows")
    return [calendar_row_to_event(r) for r in rows]


def parse_calendar_json(text):
    data = json.loads(text)
    if isinstance(data, dict):
        data = data.get("events") or data.get("calendar") or []
    return parse_calendar_rows(data)


def parse_calendar_csv(text):
    rows = list(csv.DictReader(io.StringIO(text)))
    return parse_calendar_rows(
        [{k.strip().lower(): v for k, v in r.items() if k} for r in rows])


def parse_calendar_html(html_text):
    """Saved Investing economic-calendar HTML -> [NewsEvent].

    Reads table rows carrying data-event-datetime; cells are taken in
    calendar order (time, currency, impact icons, event, actual,
    forecast, previous). This parses a page the user saved in their
    own browser; it is not a scraper and fetches nothing."""
    events = []
    for row_html in re.findall(r"<tr[^>]*data-event-datetime=\"([^\"]+)\""
                               r"[^>]*>(.*?)</tr>", html_text,
                               flags=re.S | re.I):
        when, body = row_html
        cells = re.findall(r"<td[^>]*>(.*?)</td>", body, flags=re.S | re.I)
        text = [unescape(re.sub(r"<[^>]+>", " ", c)).strip()
                for c in cells]
        text = [re.sub(r"\s+", " ", t) for t in text]
        if len(text) < 5:
            continue
        # Impact: count filled bull icons in the raw row.
        bulls = len(re.findall(r"grayFullBullishIcon|fullBull", body))
        name = text[3] if len(text) > 3 else ""
        if not name:
            continue
        events.append(calendar_row_to_event({
            "event": name, "datetime": when.replace("/", "-").replace(" ", "T"),
            "impact": bulls or "medium",
            "actual": text[4] if len(text) > 4 else None,
            "forecast": text[5] if len(text) > 5 else None,
            "previous": text[6] if len(text) > 6 else None,
        }))
    return events


def load_calendar_file(path):
    """Calendar input file by extension: .json/.csv/.html -> events."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    lower = str(path).lower()
    if lower.endswith(".json"):
        return parse_calendar_json(text)
    if lower.endswith(".csv"):
        return parse_calendar_csv(text)
    if lower.endswith((".html", ".htm")):
        return parse_calendar_html(text)
    raise ValueError("calendar file must be .json, .csv or .html")


def fetch_investing_calendar(timeout=20):
    """Try the live calendar page once. Verified 403 (Cloudflare)
    from this machine on 26 Dec 2026; raises with that fact rather
    than working around it. Use load_calendar_file instead."""
    req = urllib.request.Request(CALENDAR_URL,
                                 headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            raise ValueError("Investing calendar response too large; refusing")
        return parse_calendar_html(body.decode("utf-8", "replace"))


# ------------------------------------------------------------------ RSS

@dataclass
class Headline:
    title: str
    published_at: str       # ISO datetime (feed time, treated as UTC)
    link: str = ""
    source: str = "investing.com"

    def __post_init__(self):
        self.title = str(self.title).strip()[:300]
        _parse_dt(self.published_at)


def parse_rss(xml_text):
    """Investing RSS -> [Headline]. Feed pubDate is 'YYYY-MM-DD
    HH:MM:SS' without zone; treated as UTC, stated in docs."""
    root = ET.fromstring(xml_text)
    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        pub = (item.findtext("pubDate") or "").strip()
        if not title or not pub:
            continue
        try:
            when = _parse_dt(pub.replace(" ", "T"))
        except ValueError:
            continue
        out.append(Headline(title=title, published_at=when.isoformat(),
                            link=(item.findtext("link") or "").strip()))
    return out


def fetch_investing_rss(feed="economy", timeout=20):
    """Live public RSS fetch (verified HTTP 200, no login, 26 Dec
    2026). One request per call; callers cache, we do not hammer."""
    if feed not in RSS_FEEDS:
        raise ValueError(f"unknown Investing RSS feed {feed!r}; "
                         f"choose from {sorted(RSS_FEEDS)} (fixed URLs only, "
                         "arbitrary URLs are refused)")
    url = RSS_FEEDS[feed]
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            raise ValueError("Investing RSS response too large; refusing")
        return parse_rss(body.decode("utf-8", "replace"))


# Keyword regime scoring: deliberately crude and bounded. Risk-off
# macro language (war, strikes, inflation surge, hawkish) vs risk-on
# (rally, ceasefire, rate cut, stimulus). It is context for
# cross-confirmation, never a standalone direction signal.
_RISK_OFF = ("strike", "attack", "war", "missile", "invasion",
             "inflation surges", "inflation jumps", "hawkish",
             "rate hike", "recession", "default", "sanction",
             "tariff", "shutdown", "selloff", "plunge", "crisis")
_RISK_ON = ("rally", "rate cut", "stimulus", "peace",
            "deal reached", "inflation cools", "inflation eases",
            "record high", "surges", "rebound", "soft landing")


def headline_signal(headlines, now=None, window_h=24.0):
    """Return (score [-1,1], reasons). Each headline inside the
    window votes by keyword hits, decayed by age (half-life 12h);
    the score is the decay-weighted mean vote, so volume alone
    cannot push it to an extreme."""
    now = _parse_dt(now) if now else datetime.now(timezone.utc)
    total_w, total_v, hits = 0.0, 0.0, []
    for h in headlines:
        age_h = (now - _parse_dt(h.published_at)).total_seconds() / 3600.0
        if age_h < -1 or age_h > window_h:
            continue
        text = h.title.lower()
        vote = (sum(1 for w in _RISK_ON if w in text)
                - sum(1 for w in _RISK_OFF if w in text))
        if not vote:
            continue
        vote = _clamp(vote, -2, 2) / 2.0
        weight = 0.5 ** (max(age_h, 0.0) / 12.0)
        total_w += weight
        total_v += weight * vote
        hits.append(h.title)
    if not total_w:
        return 0.0, ["investing headlines: no macro keyword hits in window"]
    score = _clamp(total_v / total_w, -1.0, 1.0)
    return score, [f"investing headlines: {len(hits)} macro hits, "
                   f"regime score {score:+.2f} (keyword context, "
                   f"not a direction signal)"]

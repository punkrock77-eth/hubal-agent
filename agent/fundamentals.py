"""Fundamental modifier: insider trades, high-impact news, macro regime,
political event risk. A modifier, not an oracle.

Design rules (26 Dec 2026):
- Public data only. SEC EDGAR Form 4 filings and FRED series CSV are
  reachable without a paid key (verified live 26 Dec 2026); the news
  calendar and political events are user-supplied JSON because there is
  no free, reliable, keyless calendar API we can depend on. Parsers are
  fixture-tested; live fetchers are thin and labelled.
- The combined signal can shift model probability by at most
  MAX_PROB_SHIFT (5pp), scale stake by at most [0, 1.25], and force a
  SKIP inside a high-impact news blackout or an unresolved severe
  political event window. It never creates a trade on its own: the
  strategy still needs edge after the shift.
- Orientation is explicit. Scores are signed for a "risk-on YES"
  market (YES = the underlying rises / risk assets do well). The caller
  passes orientation +1, -1, or 0 (0 = direction unknown, so only the
  blackout and size-cut parts apply, never a probability shift).
- No edge is claimed for any of this. Insider cluster buying and macro
  regime are documented regularities in equity research, but nothing
  here has been backtested on prediction markets; see
  docs/FUNDAMENTALS.md for the honest limits.
"""
import csv
import io
import json
import math
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

MAX_PROB_SHIFT = 0.05        # hard cap on probability shift, either way
MAX_SIZE_MULTIPLIER = 1.25   # stake scale ceiling when signals align
MIN_SIZE_MULTIPLIER = 0.0
NEWS_BLACKOUT_BEFORE_H = 2.0   # hours before a high-impact release
NEWS_BLACKOUT_AFTER_H = 0.5    # hours after it
SURPRISE_WINDOW_H = 24.0       # surprise direction fades after a day

USER_AGENT = "hubal-agent research (github.com/punkrock77-eth/hubal-agent)"


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def _finite(name, value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite")
    return value


def _parse_dt(value):
    """ISO-8601 to aware UTC datetime. Naive input is assumed UTC."""
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


# ---------------------------------------------------------------- insider

@dataclass
class InsiderTrade:
    insider: str            # reporting person name/id
    role: str               # "officer" | "director" | "ten_percent" | "other"
    code: str               # SEC transaction code: P buy, S sell, A award...
    shares: float
    price: float
    date: str               # ISO date/datetime of the transaction

    def __post_init__(self):
        self.shares = abs(_finite("shares", self.shares))
        self.price = abs(_finite("price", self.price))
        self.code = str(self.code).strip().upper()[:2]
        self.role = str(self.role).strip().lower()[:32] or "other"
        self.insider = str(self.insider).strip()[:128]
        _parse_dt(self.date)  # validate

    @property
    def value(self):
        return self.shares * self.price


def parse_form4_xml(xml_text):
    """Parse one SEC Form 4 ownership document into InsiderTrade rows.

    Only non-derivative transactions are read. Awards (A), option
    exercises (M), gifts (G) etc. are returned with their code so the
    scorer can ignore them; only open-market P/S count as signal.
    """
    root = ET.fromstring(xml_text)
    name = root.findtext(".//reportingOwner/reportingOwnerId/rptOwnerName") or ""
    rel = root.find(".//reportingOwner/reportingOwnerRelationship")
    role = "other"
    if rel is not None:
        if (rel.findtext("isOfficer") or "").strip() in ("1", "true"):
            role = "officer"
        elif (rel.findtext("isDirector") or "").strip() in ("1", "true"):
            role = "director"
        elif (rel.findtext("isTenPercentOwner") or "").strip() in ("1", "true"):
            role = "ten_percent"
    trades = []
    for tx in root.findall(".//nonDerivativeTable/nonDerivativeTransaction"):
        code = tx.findtext("transactionCoding/transactionCode") or ""
        shares = tx.findtext("transactionAmounts/transactionShares/value")
        price = tx.findtext("transactionAmounts/transactionPricePerShare/value")
        date = tx.findtext("transactionDate/value") or ""
        if shares is None or not date:
            continue
        trades.append(InsiderTrade(
            insider=name, role=role, code=code,
            shares=float(shares), price=float(price or 0.0), date=date))
    return trades


def insider_signal(trades, as_of=None, window_days=90):
    """Score in [-1, 1] from open-market insider trades.

    Cluster buying (>=2 distinct insiders buying in the window) is the
    strongest documented pattern; a lone buy is weaker. Selling is
    down-weighted: insiders sell for diversification/tax reasons that
    carry little information, so a sell cluster moves the score only
    half as much. Size enters via log10 of dollar value so a $5M buy
    counts more than a $5k one without dominating.
    """
    now = _parse_dt(as_of) if as_of else datetime.now(timezone.utc)
    cutoff = now - timedelta(days=window_days)
    buys, sells = [], []
    for t in trades:
        if _parse_dt(t.date) < cutoff or _parse_dt(t.date) > now:
            continue
        if t.code == "P":
            buys.append(t)
        elif t.code == "S":
            sells.append(t)
    reasons = []
    if not buys and not sells:
        return 0.0, ["insider: no open-market P/S trades in window"]
    buy_insiders = {t.insider for t in buys}
    sell_insiders = {t.insider for t in sells}
    buy_value = sum(t.value for t in buys)
    sell_value = sum(t.value for t in sells)
    score = 0.0
    if buys:
        cluster = 1.0 if len(buy_insiders) >= 2 else 0.45
        size = _clamp(math.log10(max(buy_value, 1.0)) / 7.0, 0.15, 1.0)
        score += cluster * size
        reasons.append(
            f"insider: {len(buy_insiders)} buyer(s), ${buy_value:,.0f} "
            f"open-market buys ({'cluster' if len(buy_insiders) >= 2 else 'single'})")
    if sells:
        cluster = 1.0 if len(sell_insiders) >= 2 else 0.45
        size = _clamp(math.log10(max(sell_value, 1.0)) / 7.0, 0.15, 1.0)
        score -= 0.5 * cluster * size
        reasons.append(
            f"insider: {len(sell_insiders)} seller(s), ${sell_value:,.0f} "
            f"open-market sells (down-weighted x0.5)")
    return _clamp(score, -1.0, 1.0), reasons


# ------------------------------------------------------------------- news

# Sign of a positive surprise (actual > consensus) for a risk-on YES:
# hot CPI / strong payrolls push rate-cut hopes back (risk-off, -1);
# a rate cut surprise is risk-on (+1); hot unemployment is risk-off.
NEWS_TYPES = {
    "cpi": -1, "core_cpi": -1, "ppi": -1, "nfp": -1, "payrolls": -1,
    "unemployment": -1, "jobless_claims": 1, "fomc_rate": -1,
    "rate_decision": -1, "gdp": 1, "retail_sales": 1, "pmi": 1,
}


@dataclass
class NewsEvent:
    kind: str               # key of NEWS_TYPES (unknown kinds: sign 0)
    release_at: str         # ISO datetime
    impact: str = "high"    # "high" | "medium" | "low"
    actual: float = None
    consensus: float = None
    surprise_scale: float = None  # typical |actual-consensus| for z-scoring

    def __post_init__(self):
        self.kind = str(self.kind).strip().lower()[:32]
        self.impact = str(self.impact).strip().lower()
        if self.impact not in ("high", "medium", "low"):
            raise ValueError("impact must be high, medium or low")
        _parse_dt(self.release_at)
        for name in ("actual", "consensus", "surprise_scale"):
            if getattr(self, name) is not None:
                setattr(self, name, _finite(name, getattr(self, name)))


def news_signal(events, now=None):
    """Return (score [-1,1], blackout bool, reasons).

    Blackout: inside [release-2h, release+0.5h] of a high-impact event
    the model does not trade — prices gap and spreads lie. After the
    blackout, a surprise (actual vs consensus, z-scored by
    surprise_scale when given) tilts the score for 24h, then fades.
    """
    now = _parse_dt(now) if now else datetime.now(timezone.utc)
    score, blackout, reasons = 0.0, False, []
    for ev in events:
        rel = _parse_dt(ev.release_at)
        if ev.impact == "high" and \
                rel - timedelta(hours=NEWS_BLACKOUT_BEFORE_H) <= now <= \
                rel + timedelta(hours=NEWS_BLACKOUT_AFTER_H):
            blackout = True
            reasons.append(f"news blackout: {ev.kind} release {ev.release_at}")
            continue
        if ev.actual is None or ev.consensus is None:
            continue
        age_h = (now - rel).total_seconds() / 3600.0
        if not (NEWS_BLACKOUT_AFTER_H < age_h <= SURPRISE_WINDOW_H):
            continue
        sign = NEWS_TYPES.get(ev.kind, 0)
        if sign == 0:
            continue
        scale = ev.surprise_scale or max(abs(ev.consensus) * 0.1, 1e-9)
        z = _clamp((ev.actual - ev.consensus) / scale, -2.0, 2.0)
        weight = 1.0 if ev.impact == "high" else 0.4
        fade = 1.0 - age_h / SURPRISE_WINDOW_H
        contrib = sign * (z / 2.0) * weight * fade
        score += contrib
        reasons.append(
            f"news surprise: {ev.kind} actual {ev.actual} vs consensus "
            f"{ev.consensus} (z={z:+.2f}, {age_h:.1f}h ago, contrib {contrib:+.3f})")
    return _clamp(score, -1.0, 1.0), blackout, reasons


# ------------------------------------------------------------------ macro

# FRED series reachable as keyless CSV (fredgraph.csv). Values are the
# latest observation plus change vs ~1 month earlier when available.
FRED_SERIES = {
    "vix": "VIXCLS",            # CBOE volatility index
    "ust10y": "DGS10",          # 10y Treasury yield %
    "ust2y": "DGS2",            # 2y Treasury yield %
    "dxy": "DTWEXBGS",          # broad dollar index
    "hy_spread": "BAMLH0A0HYM2",  # high-yield OAS %
}


def parse_fred_csv(text):
    """fredgraph.csv -> {series_id: [(date, value), ...]} sorted by date.
    Missing values ('.') are dropped."""
    rows = list(csv.reader(io.StringIO(text, newline="")))
    if not rows:
        return {}
    header = rows[0]
    series = {name: [] for name in header[1:]}
    for row in rows[1:]:
        if not row:
            continue
        for name, raw in zip(header[1:], row[1:]):
            try:
                series[name].append((row[0], float(raw)))
            except (TypeError, ValueError):
                continue
    return series


def fetch_fred(ids=None, timeout=20):
    """Live keyless FRED fetch. Returns {key: (latest, change_1m)} for
    the FRED_SERIES keys requested. Raises on network failure; callers
    decide whether to proceed without macro input."""
    ids = ids or list(FRED_SERIES)
    out = {}
    for key in ids:
        # One series per request: multi-series fredgraph returns a zip.
        url = ("https://fred.stlouisfed.org/graph/fredgraph.csv?id="
               + FRED_SERIES[key])
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8", "replace")
        obs = parse_fred_csv(text).get(FRED_SERIES[key], [])
        if not obs:
            continue
        latest = obs[-1][1]
        month_ago = obs[-22][1] if len(obs) >= 22 else obs[0][1]
        out[key] = (latest, latest - month_ago)
    return out


def macro_signal(snapshot):
    """Risk-on/risk-off score in [-1, 1] from {key: (latest, change_1m)}.

    Components (each capped, averaged over those present):
    - VIX level: <15 calm (+), 15-25 neutral, >30 stress (-)
    - Yield curve 10y-2y: inverted (<0) late-cycle caution (-)
    - Dollar 1m change: sharp rise tightens global liquidity (-)
    - HY spread level: >6% credit stress (-), <3.5% calm (+)
    Missing components are skipped, never invented.
    """
    parts, reasons = [], []

    def add(name, value, note):
        parts.append(_clamp(value, -1.0, 1.0))
        reasons.append(f"macro {name}: {note} -> {parts[-1]:+.2f}")

    if "vix" in snapshot:
        vix = snapshot["vix"][0]
        add("vix", (22.5 - vix) / 12.5, f"VIX {vix:.1f}")
    if "ust10y" in snapshot and "ust2y" in snapshot:
        curve = snapshot["ust10y"][0] - snapshot["ust2y"][0]
        add("curve", curve / 1.0, f"10y-2y {curve:+.2f}pp")
    if "dxy" in snapshot:
        latest, change = snapshot["dxy"]
        pct = change / latest * 100.0 if latest else 0.0
        add("dxy", -pct / 3.0, f"dollar {pct:+.1f}% in 1m")
    if "hy_spread" in snapshot:
        hy = snapshot["hy_spread"][0]
        add("hy_spread", (4.75 - hy) / 2.25, f"HY OAS {hy:.2f}%")
    if not parts:
        return 0.0, ["macro: no components supplied"]
    return _clamp(sum(parts) / len(parts), -1.0, 1.0), reasons


# --------------------------------------------------------------- politics

@dataclass
class PoliticalEvent:
    label: str              # e.g. "tariff announcement", "election"
    starts_at: str          # ISO datetime the risk window opens
    ends_at: str = None     # ISO datetime it resolves (None = open-ended)
    severity: int = 3       # 1 minor .. 5 regime-changing
    resolved: bool = False

    def __post_init__(self):
        self.label = str(self.label).strip()[:128]
        if isinstance(self.severity, bool) or not isinstance(self.severity, int) \
                or not 1 <= self.severity <= 5:
            raise ValueError("severity must be an integer in [1, 5]")
        _parse_dt(self.starts_at)
        if self.ends_at is not None:
            _parse_dt(self.ends_at)


def political_signal(events, now=None):
    """Return (size_multiplier in [0,1], blackout bool, reasons).

    Politics is treated as variance, not direction: an unresolved
    severe event (>=4) inside its window blacks out new entries;
    lesser events only cut size. It never shifts probability — the
    agent does not guess election/tariff outcomes.
    """
    now = _parse_dt(now) if now else datetime.now(timezone.utc)
    multiplier, blackout, reasons = 1.0, False, []
    for ev in events:
        if ev.resolved:
            continue
        start = _parse_dt(ev.starts_at)
        end = _parse_dt(ev.ends_at) if ev.ends_at else None
        if now < start or (end is not None and now > end):
            continue
        if ev.severity >= 4:
            blackout = True
            reasons.append(
                f"political blackout: {ev.label} (severity {ev.severity}, unresolved)")
        else:
            cut = 1.0 - 0.15 * ev.severity
            multiplier = min(multiplier, cut)
            reasons.append(
                f"political risk: {ev.label} (severity {ev.severity}) "
                f"size x{cut:.2f}")
    return multiplier, blackout, reasons


# -------------------------------------------------------------- combine

@dataclass
class FundamentalModifier:
    score: float = 0.0             # combined directional score [-1, 1]
    prob_shift: float = 0.0        # signed, capped at MAX_PROB_SHIFT
    size_multiplier: float = 1.0   # [0, MAX_SIZE_MULTIPLIER]
    blackout: bool = False
    reasons: list = field(default_factory=list)

    def to_dict(self):
        return {"score": round(self.score, 4),
                "prob_shift": round(self.prob_shift, 4),
                "size_multiplier": round(self.size_multiplier, 4),
                "blackout": self.blackout, "reasons": self.reasons}


# Component weights in the combined directional score. Insider is the
# most market-specific; macro is background regime; news surprise is
# fast-decaying. Weights are judgement, not fitted parameters.
WEIGHTS = {"insider": 0.45, "news": 0.30, "macro": 0.25}


def combine(insider=0.0, news=0.0, macro=0.0, news_blackout=False,
            political_multiplier=1.0, political_blackout=False,
            component_reasons=()):
    """Combine component scores into a capped modifier.

    Directional score = weighted mean over components actually present
    (nonzero). prob_shift = score * MAX_PROB_SHIFT. Size multiplier
    rises only when |score| is strong (>=0.6) and no blackout/risk cut
    applies; it falls as |score| weakens toward disagreement. A
    blackout zeroes size regardless.
    """
    present = [(WEIGHTS[k], v) for k, v in
               (("insider", insider), ("news", news), ("macro", macro)) if v]
    reasons = list(component_reasons)
    if present:
        score = sum(w * v for w, v in present) / sum(w for w, _ in present)
    else:
        score = 0.0
    score = _clamp(score, -1.0, 1.0)
    prob_shift = score * MAX_PROB_SHIFT
    blackout = bool(news_blackout or political_blackout)
    if blackout:
        multiplier = 0.0
    else:
        # 0.75 base when signals are absent/weak, up to 1.25 only on a
        # strong aligned score; political risk cuts on top.
        base = 0.75 + 0.5 * max(0.0, (abs(score) - 0.2) / 0.8)
        multiplier = _clamp(base * political_multiplier,
                            MIN_SIZE_MULTIPLIER, MAX_SIZE_MULTIPLIER)
    reasons.append(
        f"fundamentals: score={score:+.3f} prob_shift={prob_shift:+.3f} "
        f"(cap {MAX_PROB_SHIFT}) size x{multiplier:.2f}"
        + (" BLACKOUT" if blackout else ""))
    return FundamentalModifier(score=score, prob_shift=prob_shift,
                               size_multiplier=multiplier,
                               blackout=blackout, reasons=reasons)


def modifier_from_inputs(data, now=None):
    """Build a modifier from a JSON-able dict (CLI --fundamentals file):

    {"insider_trades": [{insider, role, code, shares, price, date}...],
     "news_events":    [{kind, release_at, impact, actual, consensus,
                         surprise_scale}...],
     "macro":          {"vix": [latest, change_1m], ...},
     "political_events": [{label, starts_at, ends_at, severity,
                           resolved}...]}
    Every section is optional; absent data contributes nothing.
    """
    if not isinstance(data, dict):
        raise ValueError("fundamentals input must be a JSON object")
    unknown = set(data) - {"insider_trades", "news_events", "macro",
                           "political_events", "crowd"}
    if unknown:
        raise ValueError(f"unknown fundamentals sections: {sorted(unknown)}")
    reasons = []
    insider = news = macro = 0.0
    news_blackout = political_blackout = False
    political_multiplier = 1.0
    if data.get("insider_trades"):
        trades = [InsiderTrade(**row) for row in data["insider_trades"]]
        insider, r = insider_signal(trades, as_of=now)
        reasons += r
    if data.get("news_events"):
        events = [NewsEvent(**row) for row in data["news_events"]]
        news, news_blackout, r = news_signal(events, now=now)
        reasons += r
    if data.get("macro"):
        snapshot = {k: (float(v[0]), float(v[1]))
                    for k, v in data["macro"].items()}
        macro, r = macro_signal(snapshot)
        reasons += r
    if data.get("political_events"):
        events = [PoliticalEvent(**row) for row in data["political_events"]]
        political_multiplier, political_blackout, r = \
            political_signal(events, now=now)
        reasons += r
    return combine(insider=insider, news=news, macro=macro,
                   news_blackout=news_blackout,
                   political_multiplier=political_multiplier,
                   political_blackout=political_blackout,
                   component_reasons=reasons)


def load_modifier_file(path, now=None):
    with open(path) as fh:
        return modifier_from_inputs(json.load(fh), now=now)


# ------------------------------------------------- contrarian / crowding
#
# The point of the fundamental layer (user clarification, 26 Dec 2026):
# when a prediction market is crowded into YES on rumour/expectation,
# the price has usually already paid for the good news. If fundamentals
# point the other way, Hubal may take the opposite side — "buy the
# rumour, sell the fact" — but only inside the same hard caps. If
# fundamentals agree with the crowd, it may follow, at reduced size,
# because the entry price is already expensive. No edge is claimed:
# crowding is a risk flag, not a proven signal.

CROWDED_THRESHOLD = 0.55     # crowding score at/above = crowded trade
DIVERGENCE_THRESHOLD = 0.35  # crowd-vs-fundamental divergence to flag
MAX_CONTRARIAN_SHIFT = 0.03  # extra probability shift cap, on top of
                             # the fundamental shift (total still small)


@dataclass
class CrowdSnapshot:
    """Crowding inputs beyond the market price itself. All optional;
    missing inputs simply do not contribute (never invented)."""
    volume_change_pct: float = None   # e.g. 150 = volume +150% vs baseline
    oi_change_pct: float = None       # open-interest change %, if known
    sentiment: float = None           # news/social tone toward YES [-1, 1]

    def __post_init__(self):
        for name in ("volume_change_pct", "oi_change_pct", "sentiment"):
            if getattr(self, name) is not None:
                setattr(self, name, _finite(name, getattr(self, name)))
        if self.sentiment is not None:
            self.sentiment = _clamp(self.sentiment, -1.0, 1.0)


@dataclass
class CrowdingResult:
    side: str = None        # "YES" / "NO" / None (not crowded)
    score: float = 0.0      # 0..1
    reasons: list = field(default_factory=list)


def crowding_signal(yes_price, price_change_24h=0.0, crowd=None):
    """Detect a crowded trade: extreme price + fast move + surging
    volume/OI + one-sided sentiment, all pointing the same way.

    Components (weighted mean over those present): price extremity
    (starts at 0.75/0.25), 24h momentum aligned with the extreme side,
    volume surge, OI surge, sentiment aligned with the side. A high
    score means the implied probability has likely already priced in
    the rumour — it does NOT prove the price is wrong.
    """
    crowd = crowd or CrowdSnapshot()
    if yes_price >= 0.5:
        side, extremity = "YES", _clamp((yes_price - 0.75) / 0.25, 0.0, 1.0)
        direction = 1
    else:
        side, extremity = "NO", _clamp((0.25 - yes_price) / 0.25, 0.0, 1.0)
        direction = -1
    parts = [(0.40, extremity)]
    reasons = [f"crowding: {side} price {yes_price:.3f} extremity {extremity:.2f}"]
    momentum = direction * price_change_24h
    if price_change_24h:
        parts.append((0.20, _clamp(momentum / 0.15, 0.0, 1.0)))
        reasons.append(f"crowding: 24h move {price_change_24h:+.3f} "
                       f"{'with' if momentum > 0 else 'against'} the crowd")
    if crowd.volume_change_pct is not None:
        parts.append((0.15, _clamp(crowd.volume_change_pct / 200.0, 0.0, 1.0)))
        reasons.append(f"crowding: volume {crowd.volume_change_pct:+.0f}% vs baseline")
    if crowd.oi_change_pct is not None:
        parts.append((0.10, _clamp(crowd.oi_change_pct / 100.0, 0.0, 1.0)))
        reasons.append(f"crowding: open interest {crowd.oi_change_pct:+.0f}%")
    if crowd.sentiment is not None:
        aligned = direction * crowd.sentiment
        parts.append((0.15, _clamp(aligned, 0.0, 1.0)))
        reasons.append(f"crowding: sentiment toward YES {crowd.sentiment:+.2f}")
    score = sum(w * v for w, v in parts) / sum(w for w, _ in parts)
    crowded = score >= CROWDED_THRESHOLD and extremity > 0
    reasons.append(f"crowding: score {score:.2f} "
                   f"({'CROWDED ' + side if crowded else 'not crowded'})")
    return CrowdingResult(side=side if crowded else None,
                          score=round(score, 4), reasons=reasons)


def news_phase(events, now=None):
    """Rumour-vs-fact phase from the nearest high-impact event:
    "rumour" (release ahead), "fact_in_line" (released, |z| <= 0.5 —
    the fact matched the rumour, sell-the-fact territory),
    "fact_surprise" (released, |z| > 1), or "none". Returns
    (phase, surprise_sign) where surprise_sign is the risk-on sign of
    the surprise (+1/-1/0)."""
    now = _parse_dt(now) if now else datetime.now(timezone.utc)
    best = None
    for ev in events:
        if ev.impact != "high":
            continue
        rel = _parse_dt(ev.release_at)
        age_h = (now - rel).total_seconds() / 3600.0
        if -72.0 <= age_h < 0:
            cand = ("rumour", 0, abs(age_h))
        elif 0 <= age_h <= SURPRISE_WINDOW_H and \
                ev.actual is not None and ev.consensus is not None:
            scale = ev.surprise_scale or max(abs(ev.consensus) * 0.1, 1e-9)
            z = (ev.actual - ev.consensus) / scale
            sign = NEWS_TYPES.get(ev.kind, 0)
            surprise_sign = sign * (1 if z > 0 else -1 if z < 0 else 0)
            if abs(z) <= 0.5:
                cand = ("fact_in_line", surprise_sign, age_h)
            elif abs(z) > 1.0:
                cand = ("fact_surprise", surprise_sign, age_h)
            else:
                cand = ("fact_mild", surprise_sign, age_h)
        else:
            continue
        if best is None or cand[2] < best[2]:
            best = cand
    if best is None:
        return "none", 0
    return best[0], best[1]


@dataclass
class ContrarianAssessment:
    prob_shift_yes: float = 0.0    # extra shift to YES fair, capped
    size_multiplier: float = 1.0
    skip: bool = False
    candidate_side: str = None     # "YES"/"NO" contrarian candidate
    reasons: list = field(default_factory=list)


def assess_contrarian(crowding, fundamental_score_yes, phase="none",
                      surprise_sign=0):
    """Crowd direction vs fundamental direction, in YES terms.

    fundamental_score_yes: combined fundamental score already oriented
    so + means fundamentals favour YES. Cases:
    - Not crowded: no contrarian action.
    - Crowded + fundamentals agree: follow at half size (price already
      expensive), no extra shift.
    - Crowded + fundamentals diverge strongly: contrarian candidate on
      the opposite side, extra shift toward it capped at
      MAX_CONTRARIAN_SHIFT, size x0.75 (brave, not reckless).
    - Sell-the-fact: crowded + fact released in line with the rumour:
      extra shift against the crowd (the good news was priced in),
      size x0.75, candidate flagged.
    - Fact surprise against the crowd: do not fight fresh momentum
      blindly — skip this scan (the news blackout usually covers the
      first 30 minutes; this extends caution while price discovery is
      violent). Surprise with the crowd: do not chase, size x0.5.
    """
    reasons = list(crowding.reasons)
    if crowding.side is None:
        return ContrarianAssessment(reasons=reasons)
    crowd_dir = 1 if crowding.side == "YES" else -1
    aligned = crowd_dir * fundamental_score_yes
    divergence = crowding.score * max(0.0, -aligned)
    opposite = "NO" if crowding.side == "YES" else "YES"

    if phase == "fact_surprise" and surprise_sign:
        if surprise_sign == -crowd_dir:
            reasons.append(
                "contrarian: fact surprised AGAINST the crowd — skip, "
                "do not fight fresh momentum during price discovery")
            return ContrarianAssessment(skip=True, reasons=reasons)
        reasons.append(
            "contrarian: fact surprised WITH the crowd — do not chase, "
            "size x0.50")
        return ContrarianAssessment(size_multiplier=0.5, reasons=reasons)

    if phase == "fact_in_line":
        shift = -crowd_dir * MAX_CONTRARIAN_SHIFT * crowding.score
        reasons.append(
            f"sell-the-fact: crowded {crowding.side} and the fact matched "
            f"the rumour — priced in, shift YES {shift:+.3f}, "
            f"contrarian candidate {opposite}, size x0.75")
        return ContrarianAssessment(prob_shift_yes=shift,
                                    size_multiplier=0.75,
                                    candidate_side=opposite, reasons=reasons)

    if divergence >= DIVERGENCE_THRESHOLD:
        shift = -crowd_dir * min(MAX_CONTRARIAN_SHIFT,
                                 divergence * MAX_CONTRARIAN_SHIFT * 2)
        reasons.append(
            f"contrarian candidate {opposite}: crowded {crowding.side} "
            f"(score {crowding.score:.2f}) but fundamentals diverge "
            f"(score_yes {fundamental_score_yes:+.2f}, divergence "
            f"{divergence:.2f}) — shift YES {shift:+.3f}, size x0.75")
        return ContrarianAssessment(prob_shift_yes=shift,
                                    size_multiplier=0.75,
                                    candidate_side=opposite, reasons=reasons)

    if aligned > 0.1:
        reasons.append(
            f"crowded {crowding.side} and fundamentals agree — follow "
            f"only at half size, price already expensive")
        return ContrarianAssessment(size_multiplier=0.5, reasons=reasons)

    reasons.append(
        f"crowded {crowding.side}, fundamentals neutral/weak — no "
        f"contrarian flag, size x0.75 for crowding risk")
    return ContrarianAssessment(size_multiplier=0.75, reasons=reasons)


def inputs_to_context(data, now=None):
    """(modifier, CrowdSnapshot, phase, surprise_sign) from the same
    JSON dict modifier_from_inputs accepts, plus optional "crowd"."""
    modifier = modifier_from_inputs(data, now=now)
    crowd = CrowdSnapshot(**data["crowd"]) if data.get("crowd") else CrowdSnapshot()
    events = [NewsEvent(**row) for row in data.get("news_events", [])]
    phase, surprise_sign = news_phase(events, now=now)
    return modifier, crowd, phase, surprise_sign

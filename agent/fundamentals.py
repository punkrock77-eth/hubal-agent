"""Fundamental modifier: insider trades, high-impact news, macro regime,
political event risk. A modifier, not an oracle.

Design rules (26 Dec 2026):
- Public data only. SEC EDGAR Form 4 filings and FRED series CSV are
  reachable without a paid key (verified live 26 Dec 2026); the news
  calendar and political events are user-supplied JSON because there is
  no free, reliable, keyless calendar API we can depend on. Parsers are
  fixture-tested; live fetchers are thin and labelled.
- The combined signal can shift model probability by at most
  MAX_PROB_SHIFT (5pp), scale stake by at most [0, 1.0], and force a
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

from .parameters import (MAX_FUNDAMENTAL_SHIFT as MAX_PROB_SHIFT,
                         MAX_SIZE_MULTIPLIER, MAX_CONTRARIAN_SHIFT)
# Caps live in agent/parameters.py with their backtest justification.
# MAX_SIZE_MULTIPLIER is 1.0 since the 26 Dec 2026 restructure: an
# unproven modifier may cut size, never raise it above base.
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
        if self.surprise_scale is not None and self.surprise_scale <= 0:
            raise ValueError("surprise_scale must be positive")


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
            body = resp.read(5_000_001)
            if len(body) > 5_000_000:
                raise ValueError("FRED response too large; refusing")
            text = body.decode("utf-8", "replace")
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
        # 0.5 base when signals are absent/weak, up to 1.0 only on a
        # strong aligned score; political risk cuts on top. The
        # modifier never raises stake above the unmodified base.
        base = 0.5 + 0.5 * max(0.0, (abs(score) - 0.2) / 0.8)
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
                           "political_events", "crowd",
                           "investing_calendar", "investing_headlines",
                           "forexfactory_calendar", "x_noise"}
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
# MAX_CONTRARIAN_SHIFT imported from agent.parameters (3pp extra cap).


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


# ------------------------------------------------- news decision engine
#
# Execution discipline around high-impact releases (26 Dec 2026). The
# modifier above answers "which way do fundamentals lean?"; this engine
# answers "what may we DO about the news, right now?" as an explicit
# state machine with auditable reason codes:
#
#   PRE_NEWS   release ahead (rumour phase, crowding building)
#   BLACKOUT   release window: no entry, full stop
#   FACT       first hours after release: in-line / mild / surprise
#   POST_FACT  sell-the-fact window, effect decays with a half-life
#   NONE       no relevant event, or the news is stale (>24h = neutral)
#
# Actions: SKIP / REDUCE / FOLLOW_SMALL / CONTRARIAN_CANDIDATE /
# NEUTRAL. A contrarian flag is the strongest action and therefore the
# hardest to earn: news alone can only REDUCE or SKIP. Flagging the
# opposite side of a crowd additionally requires cross-confirmation
# from at least one independent signal (insider cluster, macro regime,
# or extreme crowding) pointing the same way, and any strong signal
# conflict forces SKIP. Caps are unchanged: news shift <= 5pp,
# contrarian extra <= 3pp, size multiplier within [0, 1.25]. No edge
# is claimed; this is execution discipline for paper forward-testing.

PRE_NEWS_WINDOW_H = 72.0       # rumour phase starts 3 days out
FACT_WINDOW_H = 4.0            # immediate post-release window
NEWS_DECAY_HALF_LIFE_H = 8.0   # post-fact effect half-life
EXTREME_CROWDING = 0.75        # crowding score that confirms by itself
CONFIRM_SCORE = 0.35           # |insider/macro| that counts as support
CONFLICT_SCORE = 0.50          # |insider/macro| strong enough to veto

# Typical |actual - consensus| per release, in the units the calendar
# is normally quoted in (CPI m/m pp, NFP thousands of jobs, FOMC pp,
# unemployment pp, claims thousands, GDP annualised pp, PMI points).
# Used only when the event does not carry its own surprise_scale; an
# explicit scale always wins, because units are the caller's to state.
RELEASE_SCALES = {
    "cpi": 0.1, "core_cpi": 0.1, "ppi": 0.2, "nfp": 50.0,
    "payrolls": 50.0, "unemployment": 0.1, "jobless_claims": 15.0,
    "fomc_rate": 0.25, "rate_decision": 0.25, "gdp": 0.5,
    "retail_sales": 0.3, "pmi": 1.0,
}


def surprise_z(event):
    """Raw (uncapped) actual-vs-consensus z for one event, or None.

    Scale precedence: the event's own surprise_scale, then the
    per-release RELEASE_SCALES default, then 10% of consensus.
    """
    if event.actual is None or event.consensus is None:
        return None
    scale = event.surprise_scale or RELEASE_SCALES.get(event.kind) \
        or max(abs(event.consensus) * 0.1, 1e-9)
    if scale <= 0:
        raise ValueError("surprise_scale must be positive")
    return (event.actual - event.consensus) / scale


def classify_surprise(z):
    """|z| <= 0.5 in_line (fact matched the rumour), <= 1 mild, else
    surprise. None (no actual yet) is "unknown"."""
    if z is None:
        return "unknown"
    if abs(z) <= 0.5:
        return "in_line"
    if abs(z) <= 1.0:
        return "mild"
    return "surprise"


@dataclass
class NewsDecision:
    state: str = "NONE"            # PRE_NEWS/BLACKOUT/FACT/POST_FACT/NONE
    action: str = "NEUTRAL"        # SKIP/REDUCE/FOLLOW_SMALL/
                                   # CONTRARIAN_CANDIDATE/NEUTRAL
    candidate_side: str = None     # "YES"/"NO" when contrarian flagged
    prob_shift_yes: float = 0.0    # total, within +/-(5pp + 3pp)
    base_shift_yes: float = 0.0    # news-surprise part, within +/-5pp
    contrarian_shift_yes: float = 0.0  # extra part, within +/-3pp
    size_multiplier: float = 1.0   # [0, MAX_SIZE_MULTIPLIER]
    event_kind: str = None
    surprise_z: float = None
    surprise_class: str = None     # in_line/mild/surprise/unknown
    age_hours: float = None        # negative before release
    decay: float = 0.0             # 1 fresh -> 0 stale
    crowding_side: str = None
    crowding_score: float = 0.0
    confirmations: list = field(default_factory=list)
    reason_codes: list = field(default_factory=list)
    reasons: list = field(default_factory=list)
    timestamp: str = None

    @property
    def skip(self):
        return self.action == "SKIP"

    def to_log_dict(self):
        """Structured paper decision log row: everything a forward-test
        audit needs to score this decision later (state, surprise,
        action, size, codes) without parsing prose."""
        return {
            "ts": self.timestamp, "state": self.state,
            "action": self.action, "candidate_side": self.candidate_side,
            "event_kind": self.event_kind,
            "surprise_z": (round(self.surprise_z, 4)
                           if self.surprise_z is not None else None),
            "surprise_class": self.surprise_class,
            "age_hours": (round(self.age_hours, 3)
                          if self.age_hours is not None else None),
            "decay": round(self.decay, 4),
            "prob_shift_yes": round(self.prob_shift_yes, 4),
            "base_shift_yes": round(self.base_shift_yes, 4),
            "contrarian_shift_yes": round(self.contrarian_shift_yes, 4),
            "size_multiplier": round(self.size_multiplier, 4),
            "crowding_side": self.crowding_side,
            "crowding_score": round(self.crowding_score, 4),
            "confirmations": list(self.confirmations),
            "reason_codes": list(self.reason_codes),
        }


def _nearest_news_event(events, now):
    """Pick the event that owns the current state: a blackout event
    first, then the most recent release inside the surprise window,
    then the soonest upcoming high-impact release inside the pre-news
    window. Returns (event, age_hours) or (None, None). Stale events
    (>24h old) never own the state; they are reported as stale by the
    caller when nothing else applies."""
    blackout = recent = upcoming = None
    for ev in events:
        if ev.impact == "low":
            continue
        age_h = (now - _parse_dt(ev.release_at)).total_seconds() / 3600.0
        if ev.impact == "high" and \
                -NEWS_BLACKOUT_BEFORE_H <= age_h <= NEWS_BLACKOUT_AFTER_H:
            if blackout is None or abs(age_h) < abs(blackout[1]):
                blackout = (ev, age_h)
        elif 0 <= age_h <= SURPRISE_WINDOW_H:
            if recent is None or age_h < recent[1]:
                recent = (ev, age_h)
        elif ev.impact == "high" and -PRE_NEWS_WINDOW_H <= age_h < 0:
            if upcoming is None or age_h > upcoming[1]:
                upcoming = (ev, age_h)
    chosen = blackout or recent or upcoming
    return chosen if chosen else (None, None)


def decide_news(events, yes_price, price_change_24h=0.0, crowd=None,
                orientation=1, insider_score=0.0, insider_cluster=False,
                macro_score=0.0, headline_score=0.0, fomo=0.0, now=None):
    """News execution decision for one market.

    insider_score / macro_score are risk-on-signed component scores
    (as insider_signal / macro_signal return them); orientation maps
    risk-on to YES (+1/-1), 0 = unknown (blackout and size cuts only,
    never a shift or a contrarian flag). Crowding is computed from the
    market price plus the optional CrowdSnapshot.
    """
    if orientation not in (-1, 0, 1):
        raise ValueError("orientation must be -1, 0 or 1")
    now = _parse_dt(now) if now else datetime.now(timezone.utc)
    crowding = crowding_signal(yes_price, price_change_24h, crowd)
    # X FOMO aligned with the crowded side is more crowd, measured:
    # it raises the crowding score (fuel for a contrarian candidate
    # when fundamentals diverge + confirm) but never confirms one.
    fomo_dir = 1 if fomo > 0 else -1 if fomo < 0 else 0
    price_dir = 1 if yes_price >= 0.5 else -1
    if fomo_dir and fomo_dir == price_dir:
        crowding.score = round(_clamp(
            crowding.score + 0.25 * abs(fomo), 0.0, 1.0), 4)
        if crowding.side is None and \
                crowding.score >= CROWDED_THRESHOLD:
            crowding.side = "YES" if price_dir > 0 else "NO"
        crowding.reasons.append(
            f"x fomo {fomo:+.2f} aligned with price side: "
            f"crowding score raised to {crowding.score:.2f}")
    d = NewsDecision(crowding_side=crowding.side,
                     crowding_score=crowding.score,
                     timestamp=now.isoformat())
    d.reasons += crowding.reasons
    ev, age_h = _nearest_news_event(events, now)
    if ev is None:
        stale = any(0 < (now - _parse_dt(e.release_at)).total_seconds()
                    / 3600.0 for e in events if e.impact != "low")
        if abs(fomo) >= 0.75:
            d.action = "REDUCE"
            d.size_multiplier = 0.5
            d.reason_codes.append("X_FOMO_NOISE")
            d.reasons.append(
                f"news decision: NONE/REDUCE extreme x fomo {fomo:+.2f} "
                "with no news/fundamental event: noise alone cuts size")
            return d
        d.reason_codes.append("NEWS_STALE" if stale else "NO_NEWS_EVENT")
        d.reasons.append("news decision: NONE/NEUTRAL ("
                         + ("last release is stale, effect decayed to "
                            "neutral" if stale else "no relevant release")
                         + ")")
        return d
    d.event_kind = ev.kind
    d.age_hours = age_h
    z = surprise_z(ev) if age_h > 0 else None
    d.surprise_z = z
    d.surprise_class = classify_surprise(z) if age_h > 0 else None
    if ev.impact == "high" and \
            -NEWS_BLACKOUT_BEFORE_H <= age_h <= NEWS_BLACKOUT_AFTER_H:
        d.state = "BLACKOUT"
    elif age_h < 0:
        d.state = "PRE_NEWS"
    elif age_h <= FACT_WINDOW_H:
        d.state = "FACT"
    else:
        d.state = "POST_FACT"
    d.decay = 1.0 if age_h <= 0 else 0.5 ** (age_h / NEWS_DECAY_HALF_LIFE_H)

    # Directional scores in YES terms (0 when orientation unknown).
    insider_yes = orientation * insider_score
    macro_yes = orientation * macro_score
    headline_yes = orientation * headline_score
    crowd_dir = {"YES": 1, "NO": -1}.get(crowding.side, 0)
    opposite = "NO" if crowding.side == "YES" else "YES"

    def confirmations_for(direction):
        """Independent signals supporting `direction` (+1 = toward YES,
        -1 = toward NO): insider cluster, macro regime, extreme
        crowding on the other side. Returns (support, conflict)."""
        support, conflict = [], []
        if insider_cluster and abs(insider_yes) >= CONFIRM_SCORE:
            (support if direction * insider_yes > 0 else conflict) \
                .append("insider_cluster")
        if abs(macro_yes) >= CONFIRM_SCORE:
            (support if direction * macro_yes > 0 else conflict) \
                .append("macro_regime")
        if abs(headline_yes) >= CONFIRM_SCORE:
            (support if direction * headline_yes > 0 else conflict) \
                .append("investing_headlines")
        if crowd_dir and direction == -crowd_dir \
                and crowding.score >= EXTREME_CROWDING:
            support.append("extreme_crowding")
        # A weak signal against is noise; a strong one vetoes.
        strong_conflict = [c for c in conflict
                           if (c == "insider_cluster"
                               and abs(insider_yes) >= CONFLICT_SCORE)
                           or (c == "macro_regime"
                               and abs(macro_yes) >= CONFLICT_SCORE)
                           or (c == "investing_headlines"
                               and abs(headline_yes) >= CONFLICT_SCORE)]
        return support, strong_conflict

    def finish(action, size, codes, note, base_shift=0.0, extra_shift=0.0,
               candidate=None, confirmations=()):
        d.action = action
        d.size_multiplier = _clamp(size, MIN_SIZE_MULTIPLIER,
                                   MAX_SIZE_MULTIPLIER)
        d.base_shift_yes = _clamp(base_shift, -MAX_PROB_SHIFT,
                                  MAX_PROB_SHIFT)
        d.contrarian_shift_yes = _clamp(extra_shift,
                                        -MAX_CONTRARIAN_SHIFT,
                                        MAX_CONTRARIAN_SHIFT)
        d.prob_shift_yes = _clamp(d.base_shift_yes
                                  + d.contrarian_shift_yes,
                                  -(MAX_PROB_SHIFT + MAX_CONTRARIAN_SHIFT),
                                  MAX_PROB_SHIFT + MAX_CONTRARIAN_SHIFT)
        d.candidate_side = candidate
        d.confirmations = list(confirmations)
        d.reason_codes += list(codes)
        d.reasons.append(
            f"news decision: {d.state}/{action} {ev.kind} "
            f"age={age_h:+.1f}h"
            + (f" z={z:+.2f} ({d.surprise_class})" if z is not None else "")
            + f" shift_yes={d.prob_shift_yes:+.3f} "
              f"size x{d.size_multiplier:.2f} [{','.join(d.reason_codes)}] "
              f"— {note}")
        return d

    if d.state == "BLACKOUT":
        return finish("SKIP", 0.0, ["NEWS_BLACKOUT"],
                      "inside the release window, no entry")
    if orientation == 0:
        return finish("REDUCE", 0.5, ["ORIENTATION_UNKNOWN"],
                      "orientation not declared: size cut only, never a "
                      "shift or contrarian flag")
    # Signal conflict vetoes any strong news action.
    if insider_cluster and abs(insider_yes) >= CONFLICT_SCORE \
            and abs(macro_yes) >= CONFLICT_SCORE \
            and insider_yes * macro_yes < 0:
        return finish("SKIP", 0.0, ["SIGNAL_CONFLICT"],
                      "insider cluster and macro regime point opposite "
                      "ways, both strong")

    # Fundamental lean excluding the news itself (insider + macro),
    # weighted as in combine() so divergence means the same thing.
    parts = [(WEIGHTS["insider"], insider_yes),
             (WEIGHTS["macro"], macro_yes)]
    present = [(w, v) for w, v in parts if v]
    fundamental_yes = (sum(w * v for w, v in present)
                       / sum(w for w, _ in present)) if present else 0.0

    if d.state == "PRE_NEWS":
        hours_to = -age_h
        if crowd_dir:
            divergence = crowding.score * max(
                0.0, -crowd_dir * fundamental_yes)
            if divergence >= DIVERGENCE_THRESHOLD:
                support, conflict = confirmations_for(-crowd_dir)
                if conflict:
                    return finish("SKIP", 0.0, ["SIGNAL_CONFLICT"],
                                  f"contrarian setup vetoed by {conflict}")
                if support:
                    extra = -crowd_dir * min(
                        MAX_CONTRARIAN_SHIFT,
                        divergence * MAX_CONTRARIAN_SHIFT * 2)
                    return finish(
                        "CONTRARIAN_CANDIDATE", 0.75,
                        ["PRE_NEWS_CROWDED", "FUNDAMENTAL_DIVERGENCE",
                         "CROSS_CONFIRMED"],
                        f"crowded {crowding.side} on rumour, fundamentals "
                        f"diverge (divergence {divergence:.2f}), confirmed "
                        f"by {support}",
                        extra_shift=extra, candidate=opposite,
                        confirmations=support)
                return finish(
                    "REDUCE", 0.5,
                    ["PRE_NEWS_CROWDED", "NEWS_UNCONFIRMED"],
                    "crowded with diverging fundamentals but no "
                    "independent confirmation: news/rumour alone never "
                    "flags contrarian")
            if crowd_dir * fundamental_yes > 0.1:
                return finish(
                    "FOLLOW_SMALL", 0.5,
                    ["PRE_NEWS_CROWDED", "FUNDAMENTALS_AGREE_CROWD"],
                    "fundamentals agree with the crowd; follow only "
                    "small, the rumour is already in the price")
            return finish("REDUCE", 0.75, ["PRE_NEWS_CROWDED"],
                          "crowded into the release, fundamentals "
                          "neutral: crowding risk cut")
        size = 0.5 if hours_to <= 24 else 0.75
        return finish("REDUCE", size, ["PRE_NEWS"],
                      f"high-impact release in {hours_to:.0f}h, entry "
                      f"size cut ahead of the print")

    # FACT / POST_FACT: the print is out.
    if z is None:
        return finish("SKIP", 0.0, ["FACT_DATA_MISSING"],
                      "release time passed but no actual/consensus "
                      "supplied: do not trade on a print we cannot read")
    sign = NEWS_TYPES.get(ev.kind, 0)
    impact_weight = 1.0 if ev.impact == "high" else 0.4
    news_score_yes = orientation * sign * _clamp(z / 2.0, -1.0, 1.0) \
        * impact_weight * d.decay
    base_shift = news_score_yes * MAX_PROB_SHIFT
    news_dir = 1 if news_score_yes > 0 else -1 if news_score_yes < 0 else 0

    if d.surprise_class == "in_line":
        # Buy the rumour, sell the fact (restored 26 Dec 2026): an
        # in-line print into a crowded market is a contrarian
        # candidate against the crowd, but only cross-confirmed.
        if crowd_dir:
            support, conflict = confirmations_for(-crowd_dir)
            if conflict:
                return finish("SKIP", 0.0, ["SIGNAL_CONFLICT"],
                              f"sell-the-fact vetoed by {conflict}",
                              base_shift=base_shift)
            if support:
                extra = -crowd_dir * MAX_CONTRARIAN_SHIFT \
                    * crowding.score * d.decay
                return finish(
                    "CONTRARIAN_CANDIDATE", 0.75,
                    ["FACT_IN_LINE", "SELL_THE_FACT", "CROSS_CONFIRMED"],
                    f"crowded {crowding.side} and the fact matched the "
                    f"rumour: priced in, confirmed by {support}",
                    base_shift=base_shift, extra_shift=extra,
                    candidate=opposite, confirmations=support)
            return finish(
                "REDUCE", 0.5, ["FACT_IN_LINE", "NEWS_UNCONFIRMED"],
                "in-line print into a crowd, but no independent "
                "confirmation: reduce, do not flag sell-the-fact",
                base_shift=base_shift)
        return finish("REDUCE", 0.75, ["FACT_IN_LINE"],
                      "fact matched consensus, no crowd to fade",
                      base_shift=base_shift)

    if d.surprise_class == "mild":
        return finish("REDUCE", 0.75, ["FACT_MILD_SURPRISE"],
                      "mild surprise: small shift, reduced size",
                      base_shift=base_shift)

    # Genuine surprise.
    if crowd_dir and news_dir == -crowd_dir:
        if d.state == "FACT":
            return finish(
                "SKIP", 0.0, ["SURPRISE_AGAINST_CROWD"],
                "fact surprised against the crowd: skip during price "
                "discovery, do not fight fresh momentum",
                base_shift=base_shift)
        support, conflict = confirmations_for(news_dir)
        if conflict:
            return finish("SKIP", 0.0, ["SIGNAL_CONFLICT"],
                          f"post-fact surprise vetoed by {conflict}",
                          base_shift=base_shift)
        if support:
            extra = news_dir * MAX_CONTRARIAN_SHIFT * crowding.score \
                * d.decay
            return finish(
                "CONTRARIAN_CANDIDATE", 0.75,
                ["POST_FACT_SURPRISE", "CROSS_CONFIRMED"],
                f"surprise broke the crowded {crowding.side} and "
                f"{support} confirm; candidate {opposite}, decayed",
                base_shift=base_shift, extra_shift=extra,
                candidate=opposite, confirmations=support)
        return finish(
            "REDUCE", 0.5, ["POST_FACT_SURPRISE", "NEWS_UNCONFIRMED"],
            "surprise against the crowd without confirmation: reduce "
            "only", base_shift=base_shift)
    if crowd_dir and news_dir == crowd_dir:
        return finish(
            "FOLLOW_SMALL", 0.5, ["SURPRISE_WITH_CROWD"],
            "surprise confirms the crowd: do not chase an expensive "
            "price, half size", base_shift=base_shift)
    support, conflict = confirmations_for(news_dir) if news_dir else ([], [])
    if conflict:
        return finish("SKIP", 0.0, ["SIGNAL_CONFLICT"],
                      f"news direction vetoed by {conflict}",
                      base_shift=base_shift)
    if support:
        return finish(
            "FOLLOW_SMALL", 0.75, ["FACT_SURPRISE", "CROSS_CONFIRMED"],
            f"surprise direction confirmed by {support}",
            base_shift=base_shift, confirmations=support)
    return finish(
        "REDUCE", 0.5, ["FACT_SURPRISE", "NEWS_UNCONFIRMED"],
        "strong print, no independent confirmation: news alone only "
        "reduces", base_shift=base_shift)


def news_context_from_inputs(data, now=None):
    """Parse the fundamentals JSON once into a news-decision context:
    events, crowd snapshot, and the insider/macro component scores the
    confirmation rule needs (insider cluster flag included)."""
    if not isinstance(data, dict):
        raise ValueError("fundamentals input must be a JSON object")
    unknown = set(data) - {"insider_trades", "news_events", "macro",
                           "political_events", "crowd",
                           "investing_calendar", "investing_headlines",
                           "forexfactory_calendar", "x_noise"}
    if unknown:
        raise ValueError(f"unknown fundamentals sections: {sorted(unknown)}")
    insider_score, insider_cluster = 0.0, False
    if data.get("insider_trades"):
        trades = [InsiderTrade(**row) for row in data["insider_trades"]]
        insider_score, _ = insider_signal(trades, as_of=now)
        now_dt = _parse_dt(now) if now else datetime.now(timezone.utc)
        cutoff = now_dt - timedelta(days=90)
        buyers = {t.insider for t in trades if t.code == "P"
                  and cutoff <= _parse_dt(t.date) <= now_dt}
        sellers = {t.insider for t in trades if t.code == "S"
                   and cutoff <= _parse_dt(t.date) <= now_dt}
        insider_cluster = len(buyers) >= 2 or len(sellers) >= 2
    macro_score = 0.0
    if data.get("macro"):
        snapshot = {k: (float(v[0]), float(v[1]))
                    for k, v in data["macro"].items()}
        macro_score, _ = macro_signal(snapshot)
    events = [NewsEvent(**row) for row in data.get("news_events", [])]
    headline_score, fomo = 0.0, 0.0
    if data.get("investing_calendar"):
        from .investing import parse_calendar_rows
        events += parse_calendar_rows(data["investing_calendar"])
    if data.get("forexfactory_calendar"):
        from .forexfactory import parse_ff_rows
        events += parse_ff_rows(data["forexfactory_calendar"])
    if data.get("investing_headlines"):
        from .investing import Headline, headline_signal
        headline_score, _ = headline_signal(
            [Headline(**row) for row in data["investing_headlines"]],
            now=now)
    if data.get("x_noise"):
        from .x_noise import XNoiseSnapshot, fomo_signal
        fomo, _ = fomo_signal(XNoiseSnapshot(**data["x_noise"]), now=now)
    return {
        "events": events,
        "headline_score": headline_score,
        "fomo": fomo,
        "crowd": CrowdSnapshot(**data["crowd"]) if data.get("crowd")
                 else CrowdSnapshot(),
        "insider_score": insider_score,
        "insider_cluster": insider_cluster,
        "macro_score": macro_score,
    }


def news_decision_from_context(context, yes_price, price_change_24h=0.0,
                               orientation=1, now=None):
    return decide_news(context["events"], yes_price,
                       price_change_24h=price_change_24h,
                       crowd=context["crowd"], orientation=orientation,
                       insider_score=context["insider_score"],
                       insider_cluster=context["insider_cluster"],
                       macro_score=context["macro_score"],
                       headline_score=context.get("headline_score", 0.0),
                       fomo=context.get("fomo", 0.0), now=now)

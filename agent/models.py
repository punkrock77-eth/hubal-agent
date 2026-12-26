"""Data models with strict input validation.

Market data comes from public APIs and local sample files. Treat it as
untrusted: reject non-finite numbers, out-of-range prices and absurd
string lengths instead of letting them flow into sizing math.
"""
import math
from dataclasses import dataclass, field, asdict
from typing import Optional

MAX_TEXT = 500


def _finite(name, value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number, got {type(value).__name__}")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return value


def _price(name, value, allow_endpoints=True):
    value = _finite(name, value)
    lo_ok = value >= 0.0 if allow_endpoints else value > 0.0
    hi_ok = value <= 1.0 if allow_endpoints else value < 1.0
    if not (lo_ok and hi_ok):
        raise ValueError(f"{name} must be a probability in [0, 1], got {value}")
    return value


def _text(name, value):
    if not isinstance(value, str):
        value = str(value)
    return value.strip()[:MAX_TEXT]


@dataclass
class Market:
    venue: str
    market_id: str
    question: str
    yes_price: float  # implied probability 0..1
    no_price: Optional[float] = None
    volume: float = 0.0
    liquidity: float = 0.0
    spread: Optional[float] = None
    price_change_24h: float = 0.0
    end_date: Optional[str] = None
    resolved_yes: Optional[bool] = None  # for backtest only
    entry_yes_price: Optional[float] = None  # historical entry price for backtest
    # Correlation group: markets sharing an event / neg-risk basket move
    # together, so exposure is capped per group (see strategy). Empty =
    # ungrouped, treated as its own group.
    group: str = ""

    def __post_init__(self):
        self.venue = _text("venue", self.venue)[:64]
        self.market_id = _text("market_id", self.market_id)[:128]
        self.question = _text("question", self.question)
        self.yes_price = _price("yes_price", self.yes_price)
        if self.no_price is None:
            self.no_price = round(1.0 - self.yes_price, 6)
        else:
            self.no_price = _price("no_price", self.no_price)
        self.volume = max(0.0, _finite("volume", self.volume))
        self.liquidity = max(0.0, _finite("liquidity", self.liquidity))
        if self.spread is not None:
            self.spread = _price("spread", self.spread)
        change = _finite("price_change_24h", self.price_change_24h)
        self.price_change_24h = max(-1.0, min(1.0, change))
        if self.end_date is not None:
            self.end_date = _text("end_date", self.end_date)[:64]
        if self.resolved_yes is not None and not isinstance(self.resolved_yes, bool):
            raise ValueError("resolved_yes must be true, false or null")
        if self.entry_yes_price is None:
            # Entry defaults to the current price. For settled markets that
            # price is 1.0/0.0, which the backtest counts as unusable rather
            # than inventing an entry price.
            self.entry_yes_price = self.yes_price
        else:
            self.entry_yes_price = _price("entry_yes_price", self.entry_yes_price)
        self.group = _text("group", self.group or "")[:128]

    def to_dict(self):
        return asdict(self)


@dataclass
class Decision:
    venue: str
    market_id: str
    question: str
    side: str
    implied: float
    fair: float
    edge: float
    kelly_fraction: float
    stake: float
    action: str
    reasons: list = field(default_factory=list)
    group: str = ""  # correlation group copied from the market
    reason_codes: list = field(default_factory=list)  # auditable codes
    news_decision: dict = None  # structured news log row, when active

    def to_dict(self):
        return asdict(self)

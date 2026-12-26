"""X (Twitter) noise/FOMO signal: structured input only, no scraping.

Access reality: X blocks this machine's browser, there is no free
official API tier we can use, and the user's X account is never to
be held or used by this agent. So this module logs into nothing,
scrapes nothing, and bypasses nothing. It consumes a structured
snapshot the user (or another tool they control) supplies as JSON:

    {"mentions_1h": 4200, "mentions_baseline_1h": 900,
     "sentiment": 0.8,            # -1 bearish .. +1 bullish on YES
     "influencer_posts": 3,       # big-account posts in the window
     "timestamp": "2026-12-26T01:00:00Z"}

and turns it into a bounded FOMO score. Extreme FOMO aligned with
the crowd raises the crowding score (fuel for a contrarian
candidate when fundamentals diverge and cross-confirm); noise
without fundamentals only reduces or skips. FOMO alone never
creates a trade and never confirms one: it is the crowd, measured.
Fixture: examples/x_noise.example.json (labelled sample).
"""
import math
from dataclasses import dataclass
from datetime import datetime, timezone

from .fundamentals import _clamp, _finite, _parse_dt

FOMO_EXTREME = 0.75     # |fomo| at/above this counts as extreme
FOMO_STALE_H = 6.0      # snapshot older than this is ignored


@dataclass
class XNoiseSnapshot:
    mentions_1h: float
    mentions_baseline_1h: float
    sentiment: float = 0.0        # -1..1, signed toward YES
    influencer_posts: int = 0
    timestamp: str = None

    def __post_init__(self):
        self.mentions_1h = abs(_finite("mentions_1h", self.mentions_1h))
        self.mentions_baseline_1h = abs(
            _finite("mentions_baseline_1h", self.mentions_baseline_1h))
        self.sentiment = _clamp(_finite("sentiment", self.sentiment),
                                -1.0, 1.0)
        self.influencer_posts = max(0, int(self.influencer_posts))
        if self.timestamp:
            _parse_dt(self.timestamp)


def fomo_signal(snapshot, now=None):
    """Return (fomo [-1,1] signed toward YES, reasons).

    Magnitude: mention surge vs baseline (log-scaled, saturates at
    ~8x), amplified by influencer posts, signed by sentiment.
    A stale snapshot (>6h) scores 0: yesterday's FOMO is not
    today's crowd."""
    if snapshot is None:
        return 0.0, []
    now = _parse_dt(now) if now else datetime.now(timezone.utc)
    if snapshot.timestamp:
        age_h = (now - _parse_dt(snapshot.timestamp)).total_seconds() / 3600
        if age_h > FOMO_STALE_H or age_h < -1:
            return 0.0, [f"x noise: snapshot stale ({age_h:.1f}h), ignored"]
    baseline = max(snapshot.mentions_baseline_1h, 1.0)
    surge = snapshot.mentions_1h / baseline
    magnitude = _clamp(math.log2(max(surge, 1.0)) / 3.0, 0.0, 1.0)
    magnitude *= 1.0 + min(snapshot.influencer_posts, 5) * 0.08
    fomo = _clamp(magnitude, 0.0, 1.0) * snapshot.sentiment
    return fomo, [f"x noise: mentions {snapshot.mentions_1h:.0f}/h vs "
                  f"baseline {baseline:.0f} ({surge:.1f}x), sentiment "
                  f"{snapshot.sentiment:+.2f}, influencer posts "
                  f"{snapshot.influencer_posts} -> FOMO {fomo:+.2f} "
                  f"(crowd measure, never a confirmation)"]

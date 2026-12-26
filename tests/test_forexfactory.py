import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from agent.forexfactory import fetch_ff_calendar, parse_ff_json, parse_ff_rows
from agent.fundamentals import news_context_from_inputs, news_decision_from_context

# Fixture in the live feed's exact format (verified 26 Dec 2026):
# title/country/date/impact/forecast/previous, no actual field.
FEED = json.dumps([
    {"title": "Core PCE Price Index m/m", "country": "USD",
     "date": "2026-12-23T08:30:00-05:00", "impact": "High",
     "forecast": "0.2%", "previous": "0.3%"},
    {"title": "Non-Farm Employment Change", "country": "USD",
     "date": "2027-01-08T08:30:00-05:00", "impact": "High",
     "forecast": "180K", "previous": "227K"},
    {"title": "Bank Holiday", "country": "GBP",
     "date": "2026-12-25T00:00:00-05:00", "impact": "Holiday",
     "forecast": "", "previous": ""},
    {"title": "CBI Realized Sales", "country": "GBP",
     "date": "2026-12-21T06:00:00-05:00", "impact": "Low",
     "forecast": "8", "previous": "9"},
])


class TestForexFactory(unittest.TestCase):
    def test_parse_feed_format_holiday_dropped(self):
        evs = parse_ff_json(FEED)
        self.assertEqual(len(evs), 3)
        self.assertEqual(evs[0].impact, "high")
        self.assertEqual(evs[0].consensus, 0.2)
        self.assertIsNone(evs[0].actual)  # feed has no actual
        self.assertEqual(evs[1].consensus, 180000)
        self.assertEqual(evs[2].impact, "low")

    def test_actual_supplied_enables_surprise(self):
        evs = parse_ff_rows([{
            "title": "Core CPI m/m", "country": "USD",
            "date": "2026-12-10T08:30:00-05:00", "impact": "High",
            "actual": "0.2%", "forecast": "0.3%", "previous": "0.3%"}])
        self.assertEqual(evs[0].kind, "core_cpi")
        self.assertEqual(evs[0].actual, 0.2)

    def test_cache_roundtrip_no_second_fetch(self):
        with tempfile.TemporaryDirectory() as td:
            cache = Path(td) / "ff.json"
            cache.write_text(json.dumps(
                {"fetched_at": 1000.0, "rows": json.loads(FEED)}))
            evs, src = fetch_ff_calendar(cache_path=cache, now=1100.0)
            self.assertEqual(src, "cache:100s")
            self.assertEqual(len(evs), 3)

    def test_blackout_integration(self):
        # High-impact release 30 min out -> BLACKOUT skip via the
        # same state machine as every other calendar.
        ctx = news_context_from_inputs({"forexfactory_calendar": [{
            "title": "Core PCE Price Index m/m", "country": "USD",
            "date": "2026-12-26T12:30:00+00:00", "impact": "High",
            "forecast": "0.2%", "previous": "0.3%"}]})
        dec = news_decision_from_context(
            ctx, 0.9, orientation=1,
            now=datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc))
        self.assertEqual(dec.action, "SKIP")
        self.assertIn("BLACKOUT", " ".join(dec.reasons).upper())


if __name__ == "__main__":
    unittest.main()

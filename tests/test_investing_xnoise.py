import unittest
from datetime import datetime, timedelta, timezone

from agent.fundamentals import decide_news, news_context_from_inputs
from agent.investing import (Headline, calendar_row_to_event,
                             headline_signal, parse_calendar_csv,
                             parse_calendar_html, parse_calendar_rows,
                             parse_rss, parse_value)
from agent.x_noise import XNoiseSnapshot, fomo_signal

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)

RSS = """<?xml version="1.0"?><rss version="2.0"><channel>
<title>Economy News</title>
<item><title>Russia strikes Kyiv after ceasefire end</title>
<pubDate>2026-12-26 11:00:00</pubDate>
<link>https://www.investing.com/news/economy-news/x-1</link></item>
<item><title>Stocks rally to record high on rate cut hopes</title>
<pubDate>2026-12-26 10:00:00</pubDate>
<link>https://www.investing.com/news/economy-news/y-2</link></item>
</channel></rss>"""

CAL_HTML = """<table><tr data-event-datetime="2026/12/10 13:30:00">
<td>13:30</td><td>USD</td>
<td><i class="grayFullBullishIcon"></i><i class="grayFullBullishIcon"></i>
<i class="grayFullBullishIcon"></i></td>
<td>Core CPI m/m</td><td>0.2%</td><td>0.3%</td><td>0.3%</td></tr>
<tr data-event-datetime="2027/01/08 13:30:00"><td>13:30</td><td>USD</td>
<td><i class="grayFullBullishIcon"></i><i class="grayFullBullishIcon"></i>
<i class="grayFullBullishIcon"></i></td>
<td>Nonfarm Payrolls</td><td></td><td>180K</td><td>227K</td></tr></table>"""


class TestInvestingCalendar(unittest.TestCase):
    def test_parse_value_units(self):
        self.assertEqual(parse_value("0.2%"), 0.2)
        self.assertEqual(parse_value("180K"), 180000)
        self.assertEqual(parse_value("-1,234"), -1234)
        self.assertIsNone(parse_value(""))
        self.assertIsNone(parse_value(None))

    def test_rows_map_to_kinds_and_surprise_units(self):
        evs = parse_calendar_rows([
            {"event": "Core CPI m/m", "datetime": "2026-12-10T13:30:00Z",
             "impact": "high", "actual": "0.2%", "forecast": "0.3%"},
            {"event": "Nonfarm Payrolls", "datetime": "2027-01-08T13:30:00Z",
             "impact": 3, "forecast": "180K"}])
        self.assertEqual([e.kind for e in evs], ["core_cpi", "nfp"])
        self.assertEqual(evs[0].actual, 0.2)
        self.assertEqual(evs[1].consensus, 180000)
        self.assertEqual(evs[1].surprise_scale, 50000)  # 50k in raw units
        self.assertEqual(evs[1].impact, "high")

    def test_csv_and_html_fixtures(self):
        csv_evs = parse_calendar_csv(
            "event,datetime,impact,actual,forecast\n"
            "Fed Interest Rate Decision,2027-01-27T19:00:00Z,high,,4.25%\n")
        self.assertEqual(csv_evs[0].kind, "fomc_rate")
        html_evs = parse_calendar_html(CAL_HTML)
        self.assertEqual([e.kind for e in html_evs], ["core_cpi", "nfp"])
        self.assertEqual(html_evs[0].impact, "high")
        self.assertEqual(html_evs[0].actual, 0.2)

    def test_calendar_event_drives_blackout(self):
        ev = calendar_row_to_event(
            {"event": "CPI m/m", "datetime": NOW.isoformat(),
             "impact": "high", "forecast": "0.3%"})
        d = decide_news([ev], 0.9, orientation=1, now=NOW)
        self.assertEqual((d.state, d.action), ("BLACKOUT", "SKIP"))
        self.assertIn("NEWS_BLACKOUT", d.reason_codes)


class TestInvestingHeadlines(unittest.TestCase):
    def test_rss_parse_and_signal(self):
        headlines = parse_rss(RSS)
        self.assertEqual(len(headlines), 2)
        score, reasons = headline_signal(headlines, now=NOW)
        self.assertLess(score, 0.35)  # mixed headlines stay near neutral
        self.assertTrue(reasons)

    def test_headline_cross_confirms_sell_the_fact(self):
        ev = calendar_row_to_event(
            {"event": "CPI m/m",
             "datetime": (NOW - timedelta(hours=1)).isoformat(),
             "impact": "high", "actual": "0.3%", "forecast": "0.3%"})
        d = decide_news([ev], 0.92, price_change_24h=0.08, orientation=1,
                        headline_score=-0.6, now=NOW)
        self.assertEqual(d.action, "CONTRARIAN_CANDIDATE")
        self.assertIn("investing_headlines", d.confirmations)
        self.assertIn("SELL_THE_FACT", d.reason_codes)


class TestXNoise(unittest.TestCase):
    def test_fomo_surge_and_stale(self):
        snap = XNoiseSnapshot(mentions_1h=8000, mentions_baseline_1h=1000,
                              sentiment=0.9, influencer_posts=4,
                              timestamp=NOW.isoformat())
        fomo, _ = fomo_signal(snap, now=NOW)
        self.assertGreaterEqual(fomo, 0.75)
        stale = XNoiseSnapshot(8000, 1000, 0.9, 4,
                               (NOW - timedelta(hours=9)).isoformat())
        self.assertEqual(fomo_signal(stale, now=NOW)[0], 0.0)

    def test_extreme_fomo_noise_reduces_without_event(self):
        d = decide_news([], 0.6, orientation=1, fomo=0.9, now=NOW)
        self.assertEqual(d.action, "REDUCE")
        self.assertIn("X_FOMO_NOISE", d.reason_codes)

    def test_fomo_raises_crowding_for_contrarian(self):
        ev = calendar_row_to_event(
            {"event": "CPI m/m",
             "datetime": (NOW + timedelta(hours=30)).isoformat(),
             "impact": "high", "forecast": "0.3%"})
        d = decide_news([ev], 0.88, price_change_24h=0.06, orientation=1,
                        macro_score=-0.6, fomo=0.9, now=NOW)
        self.assertEqual(d.action, "CONTRARIAN_CANDIDATE")
        self.assertEqual(d.candidate_side, "NO")

    def test_context_sections(self):
        ctx = news_context_from_inputs({
            "investing_calendar": [
                {"event": "CPI m/m", "datetime": NOW.isoformat(),
                 "impact": "high", "forecast": "0.3%"}],
            "investing_headlines": [
                {"title": "Missile strike sparks crisis",
                 "published_at": NOW.isoformat()}],
            "x_noise": {"mentions_1h": 8000, "mentions_baseline_1h": 1000,
                        "sentiment": 0.9, "influencer_posts": 2,
                        "timestamp": NOW.isoformat()}}, now=NOW)
        self.assertEqual(len(ctx["events"]), 1)
        self.assertLess(ctx["headline_score"], 0)
        self.assertGreater(ctx["fomo"], 0.5)


if __name__ == "__main__":
    unittest.main()

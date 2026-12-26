import sys, pathlib, unittest
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from agent.fundamentals import (CrowdSnapshot, NewsEvent, classify_surprise,
                                decide_news, news_context_from_inputs,
                                news_decision_from_context, surprise_z)
from agent.models import Market
from agent.strategy import decide

NOW = "2026-12-26T12:00:00Z"
CROWD = CrowdSnapshot(180, 60, 0.8)  # extreme crowding at 0.90


def cpi(release, actual=None, consensus=None, scale=None):
    return NewsEvent("cpi", release, "high", actual=actual,
                     consensus=consensus, surprise_scale=scale)


class TestSurpriseScoring(unittest.TestCase):
    def test_per_release_default_scales(self):
        # CPI default scale 0.1pp: +0.2 surprise = z +2.
        self.assertAlmostEqual(
            surprise_z(cpi(NOW, actual=0.5, consensus=0.3)), 2.0)
        # NFP default scale 50k: +100k = z +2 (units: thousands).
        nfp = NewsEvent("nfp", NOW, "high", actual=280, consensus=180)
        self.assertAlmostEqual(surprise_z(nfp), 2.0)
        # FOMC default scale 0.25pp.
        fomc = NewsEvent("fomc_rate", NOW, "high", actual=4.5,
                         consensus=4.25)
        self.assertAlmostEqual(surprise_z(fomc), 1.0)
        # Explicit scale wins over the default.
        self.assertAlmostEqual(
            surprise_z(cpi(NOW, actual=0.5, consensus=0.3, scale=0.05)),
            4.0)

    def test_classification_bands(self):
        self.assertEqual(classify_surprise(0.5), "in_line")
        self.assertEqual(classify_surprise(-0.8), "mild")
        self.assertEqual(classify_surprise(1.5), "surprise")
        self.assertEqual(classify_surprise(None), "unknown")

    def test_nonpositive_scale_rejected(self):
        with self.assertRaises(ValueError):
            cpi(NOW, actual=0.5, consensus=0.3, scale=0)


class TestStateMachine(unittest.TestCase):
    def test_blackout_skips(self):
        d = decide_news([cpi("2026-12-26T13:30:00Z")], 0.90, 0.12,
                        crowd=CROWD, now=NOW)
        self.assertEqual((d.state, d.action), ("BLACKOUT", "SKIP"))
        self.assertEqual(d.size_multiplier, 0.0)
        self.assertIn("NEWS_BLACKOUT", d.reason_codes)

    def test_pre_news_crowded_divergence_confirmed_flags_no(self):
        d = decide_news([cpi("2026-12-27T12:00:00Z")], 0.90, 0.12,
                        crowd=CROWD, insider_score=-0.9,
                        insider_cluster=True, now=NOW)
        self.assertEqual(d.state, "PRE_NEWS")
        self.assertEqual(d.action, "CONTRARIAN_CANDIDATE")
        self.assertEqual(d.candidate_side, "NO")
        self.assertIn("insider_cluster", d.confirmations)
        self.assertLess(d.prob_shift_yes, 0)
        self.assertGreaterEqual(d.prob_shift_yes, -0.08)

    def test_pre_news_unconfirmed_never_flags(self):
        # Crowded but not extreme, no insider/macro support: news and
        # rumour alone may only reduce.
        d = decide_news([cpi("2026-12-27T12:00:00Z")], 0.92, 0.10,
                        crowd=CrowdSnapshot(100, 30, 0.5),
                        insider_score=-0.9, insider_cluster=False, now=NOW)
        self.assertEqual(d.action, "REDUCE")
        self.assertIsNone(d.candidate_side)
        self.assertIn("NEWS_UNCONFIRMED", d.reason_codes)

    def test_pre_news_agreeing_fundamentals_follow_small(self):
        d = decide_news([cpi("2026-12-27T12:00:00Z")], 0.90, 0.12,
                        crowd=CROWD, insider_score=0.9,
                        insider_cluster=True, now=NOW)
        self.assertEqual(d.action, "FOLLOW_SMALL")
        self.assertEqual(d.size_multiplier, 0.5)

    def test_fact_in_line_sell_the_fact_confirmed(self):
        ev = cpi("2026-12-26T06:00:00Z", actual=0.32, consensus=0.3)
        d = decide_news([ev], 0.90, 0.12, crowd=CROWD,
                        macro_score=-0.6, now=NOW)
        self.assertEqual(d.state, "POST_FACT")
        self.assertEqual(d.surprise_class, "in_line")
        self.assertEqual(d.action, "CONTRARIAN_CANDIDATE")
        self.assertIn("SELL_THE_FACT", d.reason_codes)
        self.assertLess(d.contrarian_shift_yes, 0)
        self.assertGreaterEqual(d.contrarian_shift_yes, -0.03)

    def test_fact_surprise_with_crowd_no_chase(self):
        # Soft CPI (actual below consensus) is risk-on: surprise with
        # the crowded YES.
        ev = cpi("2026-12-26T10:00:00Z", actual=0.1, consensus=0.3)
        d = decide_news([ev], 0.90, 0.12, crowd=CROWD, now=NOW)
        self.assertEqual(d.state, "FACT")
        self.assertEqual(d.action, "FOLLOW_SMALL")
        self.assertIn("SURPRISE_WITH_CROWD", d.reason_codes)

    def test_fact_surprise_against_crowd_skips(self):
        ev = cpi("2026-12-26T10:00:00Z", actual=0.5, consensus=0.3)
        d = decide_news([ev], 0.90, 0.12, crowd=CROWD, now=NOW)
        self.assertEqual(d.action, "SKIP")
        self.assertIn("SURPRISE_AGAINST_CROWD", d.reason_codes)

    def test_post_fact_surprise_against_crowd_confirmed(self):
        ev = cpi("2026-12-26T00:00:00Z", actual=0.5, consensus=0.3)
        d = decide_news([ev], 0.90, 0.12, crowd=CROWD,
                        insider_score=-0.9, insider_cluster=True, now=NOW)
        self.assertEqual(d.state, "POST_FACT")
        self.assertEqual(d.action, "CONTRARIAN_CANDIDATE")
        self.assertLess(d.decay, 0.5)  # 12h old, half-life 8h

    def test_stale_news_is_neutral(self):
        ev = cpi("2026-12-24T12:00:00Z", actual=0.5, consensus=0.3)
        d = decide_news([ev], 0.90, 0.12, crowd=CROWD, now=NOW)
        self.assertEqual((d.state, d.action), ("NONE", "NEUTRAL"))
        self.assertEqual(d.prob_shift_yes, 0.0)
        self.assertIn("NEWS_STALE", d.reason_codes)

    def test_signal_conflict_skips(self):
        ev = cpi("2026-12-26T06:00:00Z", actual=0.32, consensus=0.3)
        d = decide_news([ev], 0.90, 0.12, crowd=CROWD,
                        insider_score=0.9, insider_cluster=True,
                        macro_score=-0.9, now=NOW)
        self.assertEqual(d.action, "SKIP")
        self.assertIn("SIGNAL_CONFLICT", d.reason_codes)

    def test_news_alone_strong_surprise_only_reduces(self):
        ev = cpi("2026-12-26T10:00:00Z", actual=0.1, consensus=0.3)
        d = decide_news([ev], 0.55, 0.0, now=NOW)  # not crowded
        self.assertEqual(d.action, "REDUCE")
        self.assertIn("NEWS_UNCONFIRMED", d.reason_codes)
        self.assertLessEqual(abs(d.base_shift_yes), 0.05)

    def test_orientation_zero_size_cut_only(self):
        ev = cpi("2026-12-26T06:00:00Z", actual=0.32, consensus=0.3)
        d = decide_news([ev], 0.90, 0.12, crowd=CROWD, orientation=0,
                        insider_score=-0.9, insider_cluster=True, now=NOW)
        self.assertEqual(d.action, "REDUCE")
        self.assertEqual(d.prob_shift_yes, 0.0)
        self.assertIsNone(d.candidate_side)

    def test_fact_data_missing_skips(self):
        d = decide_news([cpi("2026-12-26T10:00:00Z")], 0.55, 0.0, now=NOW)
        self.assertEqual(d.action, "SKIP")
        self.assertIn("FACT_DATA_MISSING", d.reason_codes)

    def test_log_dict_is_structured(self):
        ev = cpi("2026-12-26T06:00:00Z", actual=0.32, consensus=0.3)
        d = decide_news([ev], 0.90, 0.12, crowd=CROWD,
                        macro_score=-0.6, now=NOW)
        log = d.to_log_dict()
        for key in ("ts", "state", "action", "surprise_z", "decay",
                    "size_multiplier", "reason_codes", "confirmations"):
            self.assertIn(key, log)
        self.assertEqual(log["state"], "POST_FACT")


class TestNewsInPipeline(unittest.TestCase):
    def test_decide_carries_news_log_and_codes(self):
        ctx = news_context_from_inputs({
            "news_events": [{"kind": "cpi",
                             "release_at": "2026-12-26T13:30:00Z",
                             "impact": "high"}],
            "crowd": {"volume_change_pct": 180, "oi_change_pct": 60,
                      "sentiment": 0.8},
        }, now=NOW)
        nd = news_decision_from_context(ctx, 0.90, 0.12, orientation=1,
                                        now=NOW)
        market = Market("polymarket", "1", "q", 0.90, liquidity=100000,
                        spread=0.01, price_change_24h=0.12)
        d = decide(market, bankroll=1000, min_edge=0.001,
                   news_decision=nd)
        self.assertEqual(d.action, "SKIP")
        self.assertIn("NEWS_BLACKOUT", d.reason_codes)
        self.assertEqual(d.news_decision["state"], "BLACKOUT")
        self.assertEqual(d.to_dict()["news_decision"]["action"], "SKIP")


if __name__ == "__main__":
    unittest.main()

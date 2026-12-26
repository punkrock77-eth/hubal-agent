import sys, pathlib, unittest
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from agent.config import RiskLimits
from agent.fundamentals import combine
from agent.models import Market
from agent.parameters import VENUE_HAIRCUTS, venue_haircut
from agent.pipeline import run_pipeline
from agent.strategy import decide, estimate_fair


class TestVenueHaircut(unittest.TestCase):
    def test_haircut_only_inside_measured_band(self):
        self.assertEqual(venue_haircut("polymarket", 0.90), -0.007)
        self.assertEqual(venue_haircut("polymarket", 0.10), 0.007)
        self.assertEqual(venue_haircut("polymarket", 0.60), 0.0)
        self.assertEqual(venue_haircut("polymarket", 0.99), 0.0)
        self.assertEqual(venue_haircut("kalshi", 0.90), 0.0)
        self.assertEqual(venue_haircut("unknown-venue", 0.90), 0.0)

    def test_haircuts_are_shrunk_not_raw_gaps(self):
        # Raw pooled gaps were -2.9pp / +7.1pp / +2.84pp; applied
        # haircuts must be strictly smaller in magnitude.
        self.assertLess(abs(VENUE_HAIRCUTS["polymarket"]), 0.029)
        self.assertLess(abs(VENUE_HAIRCUTS["opinion"]), 0.071)
        self.assertLess(abs(VENUE_HAIRCUTS["predict.fun"]), 0.0284)


class TestPipeline(unittest.TestCase):
    def test_modifier_never_raises_size_above_base(self):
        m = combine(insider=1.0, news=1.0, macro=1.0)
        self.assertLessEqual(m.size_multiplier, 1.0)

    def test_total_shift_capped(self):
        from agent.fundamentals import NewsDecision
        nd = NewsDecision(state="POST_FACT", action="CONTRARIAN_CANDIDATE",
                          prob_shift_yes=0.08, size_multiplier=0.75,
                          reason_codes=["POST_FACT_SURPRISE"])
        mod = combine(insider=1.0, macro=1.0)  # +5pp shift
        market = Market("x", "1", "q", 0.50, liquidity=100000,
                        spread=0.01)
        d = decide(market, bankroll=1000, min_edge=0.001,
                   fundamentals=mod, orientation=1, news_decision=nd)
        self.assertIn("TOTAL_SHIFT_CAPPED", d.reason_codes)
        base_fair, _ = estimate_fair(market)
        self.assertLessEqual(d.fair - base_fair, 0.08 + 1e-9)

    def test_run_pipeline_sorts_and_caps(self):
        risk = RiskLimits(bankroll=1000, min_edge=0.0)
        markets = [Market("kalshi", str(i), "q", 0.50, liquidity=100000,
                          spread=0.01, price_change_24h=0.10,
                          group="g1") for i in range(20)]
        decisions = run_pipeline(markets, risk)
        buys = [d for d in decisions if d.action == "PAPER_BUY"]
        self.assertLessEqual(sum(d.stake for d in buys), 40.0)  # group cap
        self.assertTrue(all(d.reason_codes for d in decisions))

    def test_reason_codes_on_skip(self):
        d = decide(Market("kalshi", "1", "q", 0.50, liquidity=10,
                          spread=0.01))
        self.assertIn("LOW_LIQUIDITY", d.reason_codes)


if __name__ == "__main__":
    unittest.main()

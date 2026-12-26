import sys, pathlib, unittest
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from agent.fundamentals import FundamentalModifier, NewsDecision
from agent.models import Market
from agent.strategy import decide


def market(price=0.60):
    return Market("kalshi", "m1", "Q?", price, liquidity=100000,
                  spread=0.01)


class TestActiveMode(unittest.TestCase):
    def test_thin_longshot_skipped(self):
        # Edge from shrink on a deep longshot is a haircut lottery.
        d = decide(Market("polymarket", "m", "Q?", 0.04,
                          liquidity=100000, spread=0.005),
                   bankroll=10000, min_edge=0.01)
        self.assertEqual(d.action, "SKIP")
        self.assertIn("THIN_EDGE_LONGSHOT", d.reason_codes)

    def test_confirmed_thin_edge_enters(self):
        # Fundamental score aligned with YES, thin edge above the
        # confirmed 0.5pp gate but below a strict 3pp gate.
        mod = FundamentalModifier(score=0.5, prob_shift=0.02,
                                  size_multiplier=1.0)
        d = decide(market(0.60), bankroll=10000, min_edge=0.03,
                   fundamentals=mod, orientation=1)
        self.assertIn("CONFIRMED_CANDIDATE", d.reason_codes)
        self.assertEqual(d.action, "PAPER_BUY")

    def test_unconfirmed_thin_edge_skips_at_strict_gate(self):
        d = decide(market(0.60), bankroll=10000, min_edge=0.03)
        self.assertEqual(d.action, "SKIP")
        self.assertNotIn("CONFIRMED_CANDIDATE", d.reason_codes)

    def test_strong_confirmed_aggressive_sizing(self):
        news = NewsDecision(
            state="PRE_NEWS", action="CONTRARIAN_CANDIDATE",
            candidate_side="NO", prob_shift_yes=-0.04,
            size_multiplier=0.75, confirmations=["insider_cluster"],
            reason_codes=["CONTRARIAN_CANDIDATE"])
        d = decide(market(0.80), bankroll=10000, min_edge=0.03,
                   news_decision=news)
        self.assertEqual(d.side, "NO")
        self.assertEqual(d.action, "PAPER_BUY")
        self.assertIn("STRONG_CONFIRMED", d.reason_codes)
        self.assertIn("AGGRESSIVE_CONFIRMED_SIZING", d.reason_codes)
        # Cap raised to 3% of bankroll for strong confirmed.
        self.assertLessEqual(d.stake, 10000 * 0.03 * 1.25)

    def test_blackout_still_skips_when_confirmed(self):
        mod = FundamentalModifier(score=0.9, prob_shift=0.05,
                                  size_multiplier=1.0, blackout=True)
        d = decide(market(0.60), bankroll=10000, min_edge=0.01,
                   fundamentals=mod, orientation=1)
        self.assertEqual(d.action, "SKIP")
        self.assertEqual(d.stake, 0.0)

    def test_news_skip_still_skips(self):
        news = NewsDecision(state="BLACKOUT", action="SKIP",
                            size_multiplier=0.0,
                            reason_codes=["NEWS_BLACKOUT"])
        d = decide(market(0.60), bankroll=10000, min_edge=0.01,
                   news_decision=news)
        self.assertEqual(d.action, "SKIP")

    def test_active_mode_off_no_confirmed_gate(self):
        mod = FundamentalModifier(score=0.5, prob_shift=0.02,
                                  size_multiplier=1.0)
        d = decide(market(0.60), bankroll=10000, min_edge=0.03,
                   fundamentals=mod, orientation=1, active_mode=False)
        self.assertNotIn("CONFIRMED_CANDIDATE", d.reason_codes)
        self.assertEqual(d.action, "SKIP")


if __name__ == "__main__":
    unittest.main()

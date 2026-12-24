import sys, pathlib, unittest
sys.path.insert(0,str(pathlib.Path(__file__).parent.parent))
from agent.models import Market
from agent.strategy import decide, kelly, estimate_fair
from agent.backtest import run_backtest

class TestStrategy(unittest.TestCase):
    def test_kelly_positive_edge(self):
        self.assertGreater(kelly(0.6,0.5),0)
    def test_kelly_no_edge(self):
        self.assertEqual(kelly(0.4,0.5),0.0)
    def test_fair_clamped(self):
        f,_=estimate_fair(Market("x","1","q",0.99,price_change_24h=0.5))
        self.assertLessEqual(f,0.99)
    def test_thin_market_skipped(self):
        d=decide(Market("x","1","q",0.5,liquidity=10,spread=0.01))
        self.assertEqual(d.action,"SKIP")
    def test_stake_capped(self):
        d=decide(Market("x","1","q",0.10,liquidity=100000,spread=0.01,price_change_24h=0.2),
                 bankroll=1000,min_edge=0.01)
        self.assertLessEqual(d.stake,20.0)  # 2% cap
    def test_backtest_unusable_without_entry(self):
        ms=[Market("polymarket","1","q",1.0,resolved_yes=True,entry_yes_price=None)]
        # entry defaults to yes_price=1.0 -> not in (0,1) -> unusable
        r=run_backtest(ms)
        self.assertEqual(r["usable"],0)
    def test_backtest_counts(self):
        ms=[Market("kalshi",str(i),"q",1.0 if i%2 else 0.0,entry_yes_price=0.5,
                   resolved_yes=bool(i%2),volume=100000,liquidity=100000,spread=0.01)
            for i in range(20)]
        r=run_backtest(ms)
        self.assertEqual(r["usable"],20)
        self.assertIsNotNone(r["brier_score"])
if __name__=="__main__":
    unittest.main()


class TestBacktestAnalysis(unittest.TestCase):
    def test_small_bucket_kelly_uses_wilson_lower_not_point_estimate(self):
        from real_backtest import analyse
        rows = [{"venue": "x", "id": str(i), "question": "q", "created": 0,
                 "close": 200000 + i, "entry_ts": 100000 + i,
                 "entry_yes": 0.80, "resolved_yes": True, "volume": 100000,
                 "spread": None, "chg24": 0.0} for i in range(5)]
        bucket = analyse(rows)["band_79_97"]["buckets"][0]
        self.assertEqual(bucket["realized_win_rate"], 1.0)
        self.assertLess(bucket["wilson95_lower_win_rate"], 0.80)
        self.assertEqual(bucket["kelly_from_wilson_lower"], 0.0)

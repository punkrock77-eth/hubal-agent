import unittest
from agent.models import Market, Decision
from agent.strategy import decide, apply_basket_cap

def mk(mid, stake, edge=0.05):
    return Decision("test", mid, "q?", "YES", 0.5, 0.55, edge, 0.04,
                    stake, "PAPER_BUY", [])

class BasketCap(unittest.TestCase):
    def test_cap_demotes_excess_in_order(self):
        ds = [mk(str(i), 20.0) for i in range(7)]  # bankroll 1000, cap 10% = 100
        apply_basket_cap(ds, 1000.0, 0.10)
        kept = [d for d in ds if d.action == "PAPER_BUY"]
        self.assertEqual(len(kept), 5)
        self.assertEqual(sum(d.stake for d in kept), 100.0)
        for d in ds[5:]:
            self.assertEqual((d.action, d.stake), ("SKIP", 0.0))
            self.assertTrue(any("basket cap" in r for r in d.reasons))
    def test_skip_untouched_and_exact_cap_allowed(self):
        d = mk("a", 100.0); s = mk("b", 0.0); s.action = "SKIP"
        apply_basket_cap([d, s], 1000.0, 0.10)
        self.assertEqual(d.action, "PAPER_BUY")

class SizingAlignment(unittest.TestCase):
    def test_derived_kelly_cap_stake_identical_to_old(self):
        # Old: kf=min(kelly,0.25); stake=min(bankroll*kf/2, bankroll*0.02).
        # New default kelly_cap=2*max_stake_pct must not change any stake.
        for price in (0.10, 0.30, 0.50, 0.79, 0.90, 0.97):
            m = Market("t", "1", "q", price, liquidity=100000, spread=0.01,
                       price_change_24h=0.2)
            new = decide(m, min_edge=0.0)
            old = decide(m, min_edge=0.0, kelly_cap=0.25)
            self.assertEqual(new.stake, old.stake, price)
            self.assertLessEqual(new.kelly_fraction, 0.04 + 1e-9)
    def test_binding_constraint_logged(self):
        m = Market("t", "1", "q", 0.50, liquidity=100000, spread=0.01,
                   price_change_24h=0.2)
        d = decide(m, min_edge=0.0)
        self.assertTrue(any("binding=" in r for r in d.reasons))

if __name__ == "__main__":
    unittest.main()

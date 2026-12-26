import sys, pathlib, unittest, math
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from agent.models import Market, Decision
from agent.strategy import decide, apply_correlation_cap
from agent.race import RaceConfig, mppm, race_stake, simulate_race


class TestMPPM(unittest.TestCase):
    def test_flat_book_scores_zero(self):
        self.assertAlmostEqual(mppm([0.0] * 96), 0.0, places=12)

    def test_gamma10_punishes_variance(self):
        # Same mean return, volatile path must score far below steady.
        steady = mppm([0.001] * 100)
        volatile = mppm([0.05, -0.048] * 50)
        self.assertGreater(steady, 0)
        self.assertLess(volatile, 0)

    def test_ruin_is_minus_inf(self):
        self.assertEqual(mppm([0.01, -1.0]), float("-inf"))

    def test_empty_is_zero(self):
        self.assertEqual(mppm([]), 0.0)


class TestDrawdownStopDefault(unittest.TestCase):
    def test_unified_five_percent_default(self):
        from agent.config import RiskLimits
        from agent.parameters import DRAWDOWN_STOP_PCT
        self.assertEqual(DRAWDOWN_STOP_PCT, 0.05)
        self.assertEqual(RaceConfig().drawdown_stop_pct, 0.05)
        self.assertEqual(RiskLimits().drawdown_stop_pct, 0.05)
        RiskLimits(drawdown_stop_pct=0.05).validate()
        with self.assertRaises(ValueError):
            RiskLimits(drawdown_stop_pct=0).validate()


class TestRaceStake(unittest.TestCase):
    def test_fee_eats_thin_edge(self):
        cfg = RaceConfig()
        # edge 0.0005 at price 0.90 < fee/price ~0.00111 -> skip
        self.assertEqual(race_stake(cfg, 0.9005, 0.90), 0.0)

    def test_position_cap_binds(self):
        cfg = RaceConfig()
        stake = race_stake(cfg, 0.99, 0.50)
        self.assertLessEqual(stake, cfg.bankroll * cfg.max_position_pct)

    def test_exposure_room(self):
        cfg = RaceConfig()
        full = cfg.bankroll * cfg.max_total_exposure_pct
        self.assertEqual(race_stake(cfg, 0.99, 0.50, current_exposure=full), 0.0)


class TestSimulateRace(unittest.TestCase):
    def test_fees_charged_entry_and_stop_exit(self):
        cfg = RaceConfig(drawdown_stop_pct=0.004)
        ticks = [{"X": 100.0}, {"X": 90.0}]  # -10% in one tick: overshoot
        r = simulate_race(cfg, ticks, [(0, "X", 5000.0)])
        self.assertTrue(r.stopped_out)
        self.assertEqual(r.stop_tick, 1)
        # entry fee 5.00 + exit fee 0.1% of 4500 = 4.50
        self.assertAlmostEqual(r.fees_paid, 9.50, places=2)
        self.assertLess(r.final_equity, cfg.bankroll - 500.0)

    def test_stop_only_at_tick_boundary(self):
        # Price dips inside the tick list is invisible: only tick
        # boundary prices exist, so a recovery by next tick = no stop.
        cfg = RaceConfig(drawdown_stop_pct=0.02)
        ticks = [{"X": 100.0}, {"X": 99.0}, {"X": 101.0}]
        r = simulate_race(cfg, ticks, [(0, "X", 1000.0)])
        self.assertFalse(r.stopped_out)

    def test_no_entries_after_stop(self):
        cfg = RaceConfig(drawdown_stop_pct=0.01)
        ticks = [{"X": 100.0}, {"X": 50.0}, {"X": 200.0}]
        r = simulate_race(cfg, ticks, [(0, "X", 5000.0), (2, "X", 5000.0)])
        buys = [t for t in r.trades if t["side"] == "buy"]
        self.assertEqual(len(buys), 1)

    def test_flat_race_mppm_near_zero_minus_fees(self):
        cfg = RaceConfig()
        ticks = [{"X": 100.0}] * 10
        r = simulate_race(cfg, ticks, [(0, "X", 1000.0)])
        self.assertLess(r.mppm, 0)          # entry fee alone
        self.assertAlmostEqual(r.fees_paid, 1.0, places=2)


def _buy(market_id, stake, group):
    return Decision("polymarket", market_id, "q", "YES", 0.9, 0.95, 0.05,
                    0.04, stake, "PAPER_BUY", [], group=group)


class TestCorrelationCap(unittest.TestCase):
    def test_group_cap_demotes_excess(self):
        ds = [_buy("1", 30.0, "event-a"), _buy("2", 30.0, "event-a"),
              _buy("3", 30.0, "event-b")]
        apply_correlation_cap(ds, bankroll=1000.0, max_group_exposure_pct=0.04)
        self.assertEqual([d.action for d in ds],
                         ["PAPER_BUY", "SKIP", "PAPER_BUY"])
        self.assertEqual(ds[1].stake, 0.0)
        self.assertTrue(any("correlation cap" in r for r in ds[1].reasons))

    def test_ungrouped_each_own_group(self):
        ds = [_buy("1", 30.0, ""), _buy("2", 30.0, "")]
        apply_correlation_cap(ds, bankroll=1000.0, max_group_exposure_pct=0.04)
        self.assertEqual([d.action for d in ds], ["PAPER_BUY", "PAPER_BUY"])


class TestRelativeSpreadGuard(unittest.TestCase):
    def test_wide_relative_spread_on_favourite_skipped(self):
        # 0.95 favourite, spread 0.04 passes the absolute 0.10 cap but
        # is 80% of the 0.05 smaller side -> thin book skip.
        d = decide(Market("x", "1", "q", 0.95, liquidity=100000,
                          spread=0.04, price_change_24h=0.2),
                   bankroll=1000, min_edge=0.001)
        self.assertEqual(d.action, "SKIP")
        self.assertTrue(any("thin book" in r for r in d.reasons))


if __name__ == "__main__":
    unittest.main()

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


class TestAggressiveDefaultNoStopNoTarget(unittest.TestCase):
    def test_aggressive_default_no_drawdown_stop_no_profit_target(self):
        from agent.config import RiskLimits
        import agent.parameters as params
        from agent.parameters import DEFAULT_PROFILE
        self.assertEqual(DEFAULT_PROFILE, "aggressive")
        self.assertFalse(hasattr(params, "DRAWDOWN_STOP_PCT"))
        self.assertFalse(hasattr(params, "PROFIT_TARGET_PCT"))
        race, risk = RaceConfig(), RiskLimits()
        self.assertEqual((race.profile, race.max_position_pct,
                          race.max_total_exposure_pct, race.kelly_fraction),
                         ("aggressive", 0.03, 0.15, 0.5))
        self.assertEqual((risk.profile, risk.min_edge,
                          risk.max_total_exposure_pct,
                          risk.max_daily_loss_pct),
                         ("aggressive", 0.01, 0.15, 0.05))
        for obj in (race, risk):
            self.assertFalse(hasattr(obj, "drawdown_stop_pct"))
            self.assertFalse(hasattr(obj, "profit_target_pct"))
        risk.validate()

    def test_moderate_conservative_profiles_still_available(self):
        from agent.config import RiskLimits
        mod = RaceConfig.from_profile("moderate")
        cons = RaceConfig.from_profile("conservative")
        self.assertEqual((mod.max_position_pct, mod.max_total_exposure_pct),
                         (0.02, 0.10))
        self.assertEqual((cons.max_position_pct,
                          cons.max_total_exposure_pct, cons.kelly_fraction),
                         (0.01, 0.05, 0.25))
        self.assertEqual(RiskLimits.from_profile("conservative")
                         .max_stake_pct, 0.01)
        with self.assertRaises(ValueError):
            RaceConfig.from_profile("yolo")


class TestNoExitRules(unittest.TestCase):
    def test_winner_not_capped_by_profit_target(self):
        # +6% then collapse: no take-profit closes it, rides to end.
        r = simulate_race(RaceConfig(),
                          [{"X": 100.0}, {"X": 106.0}, {"X": 50.0}],
                          [(0, "X", 1000.0)])
        self.assertEqual([t["side"] for t in r.trades], ["buy"])
        self.assertLess(r.final_equity, 100_000.0)

    def test_deep_drawdown_does_not_halt_entries(self):
        ticks = [{"X": 100.0}, {"X": 50.0}, {"X": 200.0}]
        r = simulate_race(RaceConfig(), ticks,
                          [(0, "X", 5000.0), (2, "X", 5000.0)])
        buys = [t for t in r.trades if t["side"] == "buy"]
        self.assertEqual(len(buys), 2)
        self.assertGreater(r.max_drawdown_pct, 2.0)  # observed only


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
    def test_fees_charged_on_entry_only_no_stop_exit(self):
        cfg = RaceConfig()
        ticks = [{"X": 100.0}, {"X": 90.0}]
        r = simulate_race(cfg, ticks, [(0, "X", 5000.0)])
        self.assertAlmostEqual(r.fees_paid, 5.0, places=2)  # entry only
        self.assertLess(r.final_equity, cfg.bankroll - 500.0)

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

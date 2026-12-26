import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from agent.config import Config, RiskLimits, load_config_file
from agent.execution import DryRunAdapter, LiveTradingAdapter, LiveTradingDisabled
from agent.models import Market
from agent.strategy import decide
from agent.venues import _get
from agent.investing import fetch_investing_rss


class TestInputValidation(unittest.TestCase):
    def test_rejects_nan_and_out_of_range_prices(self):
        for bad in (float("nan"), float("inf"), -0.1, 1.5, "0.5", True):
            with self.assertRaises(ValueError):
                Market("x", "1", "q", bad)

    def test_truncates_long_question(self):
        m = Market("x", "1", "q" * 5000, 0.5)
        self.assertLessEqual(len(m.question), 500)

    def test_probability_band_filter(self):
        m = Market("x", "1", "q", 0.62, liquidity=100000, spread=0.01,
                   price_change_24h=0.5)
        d = decide(m, min_edge=0.0, min_probability=0.79, max_probability=0.97)
        self.assertEqual(d.action, "SKIP")
        self.assertIn("outside probability band", " ".join(d.reasons))


class TestConfig(unittest.TestCase):
    def test_default_mode_is_scan(self):
        self.assertEqual(Config().mode, "scan")

    def test_rejects_bad_risk_limits(self):
        with self.assertRaises(ValueError):
            RiskLimits(bankroll=-1).validate()
        with self.assertRaises(ValueError):
            RiskLimits(min_probability=0.97, max_probability=0.79).validate()
        with self.assertRaises(ValueError):
            RiskLimits(max_stake_pct=0.5, max_total_exposure_pct=0.1).validate()

    def test_config_file_rejects_secrets_and_unknown_keys(self):
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / "c.json"
            p.write_text(json.dumps({"api_key": "nope"}))
            with self.assertRaises(ValueError):
                load_config_file(p)
            p.write_text(json.dumps({"risk": {"max_stake": 0.5}}))  # typo key
            with self.assertRaises(ValueError):
                load_config_file(p)
            p.write_text(json.dumps({"mode": "paper", "risk": {"bankroll": 500}}))
            cfg = load_config_file(p)
            self.assertEqual((cfg.mode, cfg.risk.bankroll), ("paper", 500))


class TestExecutionGates(unittest.TestCase):
    def _decision(self):
        return decide(Market("x", "1", "q", 0.5, liquidity=100000, spread=0.01))

    def test_dry_run_places_nothing(self):
        result = DryRunAdapter().execute(self._decision())
        self.assertFalse(result["order_placed"])

    def test_live_refuses_without_opt_in(self):
        with self.assertRaises(LiveTradingDisabled):
            LiveTradingAdapter(Config(mode="scan")).execute(self._decision())
        cfg = Config(mode="auto-trade")  # no risk acknowledgement
        with self.assertRaises(LiveTradingDisabled):
            LiveTradingAdapter(cfg).execute(self._decision())

    def test_live_refuses_without_own_keys(self):
        cfg = Config(mode="auto-trade", live_risk_acknowledged=True)
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(LiveTradingDisabled):
                LiveTradingAdapter(cfg).execute(self._decision())

    def test_kill_switch_blocks_even_with_keys(self):
        cfg = Config(mode="auto-trade", live_risk_acknowledged=True)
        env = {"PREDICTION_MARKET_API_KEY": "test-only",
               "PREDICTION_MARKET_KILL_SWITCH": "1"}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(LiveTradingDisabled):
                LiveTradingAdapter(cfg).execute(self._decision())

    def test_shipped_live_adapter_never_places_order(self):
        cfg = Config(mode="auto-trade", live_risk_acknowledged=True)
        with mock.patch.dict(os.environ,
                             {"PREDICTION_MARKET_API_KEY": "test-only"}, clear=True):
            with self.assertRaises(LiveTradingDisabled):
                LiveTradingAdapter(cfg).execute(self._decision())


class TestVenueAllowlist(unittest.TestCase):
    def test_refuses_non_allowlisted_hosts(self):
        for url in ("http://gamma-api.polymarket.com/markets",
                    "https://evil.example.com/markets",
                    "file:///etc/passwd"):
            with self.assertRaises(ValueError):
                _get(url)


class TestInvestingFeedAllowlist(unittest.TestCase):
    def test_refuses_arbitrary_urls(self):
        for feed in ("https://evil.example.com/feed", "file:///etc/passwd"):
            with self.assertRaises(ValueError):
                fetch_investing_rss(feed)


class TestNoShellOut(unittest.TestCase):
    def test_shipped_code_has_no_subprocess_or_eval(self):
        root = pathlib.Path(__file__).parent.parent
        files = list(root.glob("*.py")) + list((root / "agent").glob("*.py"))
        for f in files:
            text = f.read_text()
            for bad in ("subprocess", "os.system", "eval(", "exec(",
                        "shell=True", "custom-connectors"):
                self.assertNotIn(bad, text, f"{f.name} contains {bad}")

    def test_backtest_fetch_refuses_non_allowlisted_hosts(self):
        import real_backtest
        for url in ("https://evil.example.com/x", "http://gamma-api.polymarket.com/x"):
            with self.assertRaises(ValueError):
                real_backtest.get_json(url, retries=1)


if __name__ == "__main__":
    unittest.main()

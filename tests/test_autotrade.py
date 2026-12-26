"""Auto-trade safety gates: default OFF, dry-run sends nothing,
kill switch, limits, live refusal, keys never logged."""
import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

from agent.autotrade import AutoTradeRefused, AutoTrader, MockTransport
from agent.config import Config
from agent.models import Decision


def decision(stake=10.0, codes=None):
    return Decision(venue="polymarket", market_id="m1", question="q?",
                    side="YES", implied=0.90, fair=0.92, edge=0.02,
                    kelly_fraction=0.1, stake=stake, action="PAPER_BUY",
                    reason_codes=codes or ["PAPER_BUY"])


def cfg(tmp, **kw):
    base = dict(mode="auto-trade", live_risk_acknowledged=True,
                auto_trade_confirmed=True, auto_trade_dry_run=True,
                order_log=str(pathlib.Path(tmp) / "orders.jsonl"))
    base.update(kw)
    return Config(**base)


class TestAutoTradeGates(unittest.TestCase):
    def test_default_off_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            trader = AutoTrader(cfg(tmp, mode="scan"))
            with self.assertRaises(AutoTradeRefused):
                trader.execute(decision())

    def test_missing_ack_or_confirmation_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            for kw in (dict(live_risk_acknowledged=False),
                       dict(auto_trade_confirmed=False)):
                with mock.patch.dict(os.environ, {}, clear=True):
                    with self.assertRaises(AutoTradeRefused):
                        AutoTrader(cfg(tmp, **kw)).execute(decision())

    def test_dry_run_records_but_sends_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            transport = MockTransport()
            trader = AutoTrader(cfg(tmp), transport=transport)
            result = trader.execute(decision())
            self.assertEqual(result["status"], "dry-run")
            self.assertFalse(result["order_placed"])
            self.assertEqual(len(transport.sent), 1)  # mock only
            rows = [json.loads(l) for l in
                    pathlib.Path(cfg(tmp).order_log).read_text().splitlines()]
            self.assertEqual(rows[0]["status"], "dry-run")
            self.assertFalse(rows[0]["order_placed"])

    def test_kill_switch_stops_orders(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"PREDICTION_MARKET_KILL_SWITCH": "1"}
            with mock.patch.dict(os.environ, env, clear=True):
                with self.assertRaises(AutoTradeRefused):
                    AutoTrader(cfg(tmp)).execute(decision())

    def test_per_trade_and_exposure_limits_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            trader = AutoTrader(cfg(tmp))  # bankroll 1000, cap 2% = 20
            with self.assertRaises(AutoTradeRefused):
                trader.execute(decision(stake=25.0))
            # daily committed cap 5% = 50: three 20s breach it
            trader.execute(decision(stake=20.0))
            trader.execute(decision(stake=20.0))
            with self.assertRaises(AutoTradeRefused):
                trader.execute(decision(stake=20.0))

    def test_live_request_refuses_no_transport_ships(self):
        with tempfile.TemporaryDirectory() as tmp:
            trader = AutoTrader(cfg(tmp, auto_trade_dry_run=False))
            with self.assertRaises(AutoTradeRefused):
                trader.execute(decision())

    def test_keys_never_logged(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"PREDICTION_MARKET_API_KEY": "SECRET-VALUE-123",
                   "PREDICTION_MARKET_PRIVATE_KEY": "SECRET-KEY-456"}
            with mock.patch.dict(os.environ, env, clear=True):
                AutoTrader(cfg(tmp)).execute(decision())
            log = pathlib.Path(cfg(tmp).order_log).read_text()
            self.assertNotIn("SECRET-VALUE-123", log)
            self.assertNotIn("SECRET-KEY-456", log)


if __name__ == "__main__":
    unittest.main()

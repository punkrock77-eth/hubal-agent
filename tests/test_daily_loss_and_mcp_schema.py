import datetime
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import mcp_server
from agent.ledger import daily_loss_state
from agent.models import Decision
from agent.strategy import apply_daily_loss_cap


def buy(stake, mid="m1"):
    return Decision("test", mid, "q?", "YES", 0.5, 0.6, 0.1, 0.1,
                    stake, "PAPER_BUY", [])


class DailyLossCap(unittest.TestCase):
    def test_within_budget_kept(self):
        ds = [buy(20.0), buy(20.0, "m2")]
        apply_daily_loss_cap(ds, 1000.0, 0.05)  # cap 50
        self.assertEqual([d.action for d in ds], ["PAPER_BUY", "PAPER_BUY"])

    def test_cumulative_breach_demoted(self):
        ds = [buy(30.0), buy(30.0, "m2")]
        apply_daily_loss_cap(ds, 1000.0, 0.05)
        self.assertEqual(ds[0].action, "PAPER_BUY")
        self.assertEqual((ds[1].action, ds[1].stake), ("SKIP", 0.0))
        self.assertIn("daily loss cap", ds[1].reasons[-1])

    def test_realized_loss_and_committed_count(self):
        ds = [buy(10.0)]
        # cap 50, realized -30, committed 15 -> remaining 5 < 10
        apply_daily_loss_cap(ds, 1000.0, 0.05, realized_pnl_today=-30.0,
                             committed_stake_today=15.0)
        self.assertEqual(ds[0].action, "SKIP")

    def test_realized_profit_does_not_raise_budget(self):
        ds = [buy(60.0)]
        apply_daily_loss_cap(ds, 1000.0, 0.05, realized_pnl_today=500.0)
        self.assertEqual(ds[0].action, "SKIP")

    def test_ledger_state_today_only(self):
        today = datetime.datetime.now(datetime.timezone.utc).date()
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / "ledger.jsonl"
            rows = [
                {"ts": today.isoformat() + "T01:00:00+00:00",
                 "action": "PAPER_BUY", "stake": 12.5},
                {"ts": today.isoformat() + "T02:00:00+00:00",
                 "action": "SKIP", "stake": 0, "pnl": -7.5},
                {"ts": "2020-01-01T00:00:00+00:00",
                 "action": "PAPER_BUY", "stake": 99, "pnl": -99},
                {"broken": True},
            ]
            p.write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n")
            realized, committed = daily_loss_state(p, today=today)
            self.assertEqual((realized, committed), (-7.5, 12.5))
            self.assertEqual(daily_loss_state(pathlib.Path(td) / "nope"), (0.0, 0.0))


class McpSchemaEnforcement(unittest.TestCase):
    def test_live_string_rejected_not_coerced(self):
        with self.assertRaises(ValueError):
            mcp_server.call_tool("hubal_scan", {"live": "false"})

    def test_bool_is_not_int_or_number(self):
        with self.assertRaises(ValueError):
            mcp_server.call_tool("hubal_scan", {"top": True})
        with self.assertRaises(ValueError):
            mcp_server.call_tool("hubal_scan", {"min_edge": True})

    def test_unknown_and_out_of_range_rejected(self):
        with self.assertRaises(ValueError):
            mcp_server.call_tool("hubal_scan", {"nope": 1})
        with self.assertRaises(ValueError):
            mcp_server.call_tool("hubal_scan", {"top": 999})
        with self.assertRaises(ValueError):
            mcp_server.call_tool("hubal_modes", {"live": True})

    def test_valid_call_still_works(self):
        out = mcp_server.call_tool("hubal_scan", {"live": False, "top": 2})
        self.assertIn("sample", out)


if __name__ == "__main__":
    unittest.main()

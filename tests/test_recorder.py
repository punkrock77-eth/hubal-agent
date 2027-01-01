import contextlib
import io
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import record_snapshots
from agent import venues
from agent.models import Market
from agent.recorder import append_snapshots

GAMMA_ROW = {
    "id": "101", "question": "Will it rain?",
    "outcomePrices": '["0.62", "0.38"]', "volume": "1500.5",
    "liquidity": "900", "spread": 0.02, "endDate": "2027-01-31T00:00:00Z",
    "negRiskMarketID": "", "events": [{"slug": "rain"}],
}


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


class RecorderTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = pathlib.Path(tmp.name) / "logs" / "snapshots.jsonl"

    def run_cli(self, *args):
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            return record_snapshots.main(["--log", str(self.log), *args])

    def test_row_keeps_the_quoted_price_and_time(self):
        with mock.patch.object(venues, "_get", return_value=[GAMMA_ROW]):
            markets = venues.polymarket_live()
        n = append_snapshots(self.log, markets, ts="2026-12-31T12:00:00+00:00")
        self.assertEqual(n, 1)
        self.assertEqual(read(self.log), [{
            "ts": "2026-12-31T12:00:00+00:00", "venue": "polymarket",
            "market_id": "101", "question": "Will it rain?",
            "yes_price": 0.62, "no_price": 0.38, "spread": 0.02,
            "volume": 1500.5, "liquidity": 900.0,
            "end_date": "2027-01-31T00:00:00Z", "group": "rain",
        }])

    def test_later_scans_append(self):
        first = Market("polymarket", "1", "Q", 0.4)
        later = Market("polymarket", "1", "Q", 0.7)
        append_snapshots(self.log, [first], ts="t1")
        append_snapshots(self.log, [later], ts="t2")
        self.assertEqual([(r["ts"], r["yes_price"]) for r in read(self.log)],
                         [("t1", 0.4), ("t2", 0.7)])

    def test_no_markets_writes_no_file(self):
        self.assertEqual(append_snapshots(self.log, []), 0)
        self.assertFalse(self.log.exists())

    def test_cli_repeats_and_survives_a_failed_scan(self):
        market = Market("polymarket", "1", "Q", 0.4)
        with mock.patch.object(venues, "polymarket_live",
                               side_effect=[[market], OSError("down"),
                                            [market]]) as fetch, \
                mock.patch.object(record_snapshots.time, "sleep") as sleep:
            code = self.run_cli("--interval-minutes", "5", "--scans", "3",
                                "--limit", "20")
        self.assertEqual(code, 0)
        self.assertEqual(len(read(self.log)), 2)
        self.assertEqual(sleep.call_args_list, [mock.call(300.0)] * 2)
        fetch.assert_called_with(limit=20)

    def test_cli_reports_when_nothing_was_recorded(self):
        with mock.patch.object(venues, "polymarket_live",
                               side_effect=OSError("down")):
            self.assertEqual(self.run_cli(), 1)
        self.assertFalse(self.log.exists())


if __name__ == "__main__":
    unittest.main()

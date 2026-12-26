import unittest

from backtest_band_88_98 import band_stats


class BandStatsTest(unittest.TestCase):
    def test_realised_is_headline_and_band_filters(self):
        rows = [
            {"entry_yes": 0.90, "resolved_yes": True},
            {"entry_yes": 0.95, "resolved_yes": False},
            {"entry_yes": 0.10, "resolved_yes": False},   # favourite No at 0.90, won
            {"entry_yes": 0.60, "resolved_yes": True},    # outside 88-98
            {"entry_yes": 0.99, "resolved_yes": True},    # outside 88-98
        ]
        s = band_stats(rows, 0.88, 0.98)
        self.assertEqual(s["n"], 3)
        self.assertAlmostEqual(s["realised_win_rate"], 2 / 3, places=4)
        self.assertAlmostEqual(s["expected_win_rate"], (0.90 + 0.95 + 0.90) / 3, places=4)
        self.assertEqual(s["staked"], 30)


if __name__ == "__main__":
    unittest.main()

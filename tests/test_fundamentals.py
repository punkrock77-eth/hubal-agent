import sys, pathlib, unittest
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from agent.fundamentals import (
    InsiderTrade, NewsEvent, PoliticalEvent, combine, insider_signal,
    macro_signal, modifier_from_inputs, news_signal, parse_form4_xml,
    parse_fred_csv, political_signal, MAX_PROB_SHIFT, MAX_SIZE_MULTIPLIER)
from agent.models import Market
from agent.strategy import decide

NOW = "2026-12-26T12:00:00Z"

FORM4 = """<?xml version="1.0"?>
<ownershipDocument>
 <reportingOwner>
  <reportingOwnerId><rptOwnerName>DOE JANE</rptOwnerName></reportingOwnerId>
  <reportingOwnerRelationship><isDirector>0</isDirector><isOfficer>1</isOfficer>
  <officerTitle>CEO</officerTitle></reportingOwnerRelationship>
 </reportingOwner>
 <nonDerivativeTable>
  <nonDerivativeTransaction>
   <transactionDate><value>2026-12-20</value></transactionDate>
   <transactionCoding><transactionCode>P</transactionCode></transactionCoding>
   <transactionAmounts>
    <transactionShares><value>20000</value></transactionShares>
    <transactionPricePerShare><value>50.0</value></transactionPricePerShare>
   </transactionAmounts>
  </nonDerivativeTransaction>
  <nonDerivativeTransaction>
   <transactionDate><value>2026-12-20</value></transactionDate>
   <transactionCoding><transactionCode>A</transactionCode></transactionCoding>
   <transactionAmounts>
    <transactionShares><value>5000</value></transactionShares>
    <transactionPricePerShare><value>0</value></transactionPricePerShare>
   </transactionAmounts>
  </nonDerivativeTransaction>
 </nonDerivativeTable>
</ownershipDocument>"""


def buy(insider, value, date="2026-12-20"):
    return InsiderTrade(insider, "officer", "P", value / 50.0, 50.0, date)


class TestInsider(unittest.TestCase):
    def test_form4_parse(self):
        trades = parse_form4_xml(FORM4)
        self.assertEqual(len(trades), 2)
        self.assertEqual(trades[0].role, "officer")
        self.assertEqual(trades[0].value, 1_000_000.0)

    def test_cluster_buy_beats_single_and_awards_ignored(self):
        single, _ = insider_signal([buy("A", 1_000_000)], as_of=NOW)
        cluster, reasons = insider_signal(
            [buy("A", 1_000_000), buy("B", 250_000)], as_of=NOW)
        self.assertGreater(cluster, single)
        self.assertTrue(any("cluster" in r for r in reasons))
        award = InsiderTrade("A", "officer", "A", 99999, 50.0, "2026-12-20")
        score, _ = insider_signal([award], as_of=NOW)
        self.assertEqual(score, 0.0)

    def test_sells_downweighted_and_window(self):
        sell = InsiderTrade("A", "officer", "S", 20000, 50.0, "2026-12-20")
        sell2 = InsiderTrade("B", "director", "S", 20000, 50.0, "2026-12-20")
        score, _ = insider_signal([sell, sell2], as_of=NOW)
        self.assertLess(score, 0)
        self.assertGreater(score, -0.6)  # half weight, not full
        old, _ = insider_signal([buy("A", 1_000_000, "2026-01-01")], as_of=NOW)
        self.assertEqual(old, 0.0)


class TestNews(unittest.TestCase):
    def test_blackout_window(self):
        ev = NewsEvent("cpi", "2026-12-26T13:30:00Z", "high")
        _, blackout, _ = news_signal([ev], now=NOW)  # 1.5h before
        self.assertTrue(blackout)
        _, blackout, _ = news_signal([ev], now="2026-12-26T08:00:00Z")
        self.assertFalse(blackout)

    def test_hot_cpi_surprise_is_risk_off_and_fades(self):
        ev = NewsEvent("cpi", "2026-12-26T06:00:00Z", "high",
                       actual=0.5, consensus=0.3, surprise_scale=0.1)
        score, blackout, _ = news_signal([ev], now=NOW)
        self.assertFalse(blackout)
        self.assertLess(score, 0)
        stale, _, _ = news_signal([ev], now="2026-12-28T12:00:00Z")
        self.assertEqual(stale, 0.0)

    def test_medium_impact_no_blackout(self):
        ev = NewsEvent("pmi", "2026-12-26T13:00:00Z", "medium")
        _, blackout, _ = news_signal([ev], now=NOW)
        self.assertFalse(blackout)


class TestMacro(unittest.TestCase):
    def test_fred_csv_parse_drops_missing(self):
        parsed = parse_fred_csv(
            "observation_date,VIXCLS,DGS10\n2026-12-22,14.1,4.10\n"
            "2026-12-23,.,4.12\n")
        self.assertEqual(parsed["VIXCLS"], [("2026-12-22", 14.1)])
        self.assertEqual(len(parsed["DGS10"]), 2)

    def test_calm_vs_stress_regime(self):
        calm, _ = macro_signal({"vix": (13.0, -2.0), "ust10y": (4.2, 0),
                                "ust2y": (3.8, 0), "hy_spread": (3.0, 0)})
        stress, _ = macro_signal({"vix": (38.0, 10.0), "ust10y": (4.0, 0),
                                  "ust2y": (4.6, 0), "hy_spread": (7.5, 0)})
        self.assertGreater(calm, 0.4)
        self.assertLess(stress, -0.4)

    def test_missing_components_not_invented(self):
        score, reasons = macro_signal({})
        self.assertEqual(score, 0.0)
        self.assertTrue(any("no components" in r for r in reasons))


class TestPolitics(unittest.TestCase):
    def test_severe_unresolved_blackouts(self):
        ev = PoliticalEvent("election", "2026-12-26T00:00:00Z",
                            "2026-12-27T00:00:00Z", severity=5)
        mult, blackout, _ = political_signal([ev], now=NOW)
        self.assertTrue(blackout)
        ev.resolved = True
        mult, blackout, _ = political_signal([ev], now=NOW)
        self.assertFalse(blackout)
        self.assertEqual(mult, 1.0)

    def test_minor_event_cuts_size_only(self):
        ev = PoliticalEvent("tariff talk", "2026-12-01T00:00:00Z",
                            "2027-01-31T00:00:00Z", severity=2)
        mult, blackout, _ = political_signal([ev], now=NOW)
        self.assertFalse(blackout)
        self.assertAlmostEqual(mult, 0.70)


class TestCombineAndDecide(unittest.TestCase):
    def test_caps_hold_at_extremes(self):
        m = combine(insider=1.0, news=1.0, macro=1.0)
        self.assertLessEqual(m.prob_shift, MAX_PROB_SHIFT)
        self.assertLessEqual(m.size_multiplier, MAX_SIZE_MULTIPLIER)
        m = combine(insider=-1.0, news=-1.0, macro=-1.0)
        self.assertGreaterEqual(m.prob_shift, -MAX_PROB_SHIFT)

    def test_blackout_zeroes_size_and_skips_decision(self):
        mod = combine(insider=1.0, news_blackout=True)
        self.assertTrue(mod.blackout)
        self.assertEqual(mod.size_multiplier, 0.0)
        market = Market("x", "1", "q", 0.80, liquidity=100000,
                        spread=0.01, price_change_24h=0.2)
        d = decide(market, bankroll=1000, min_edge=0.001,
                   fundamentals=mod, orientation=1)
        self.assertEqual(d.action, "SKIP")
        self.assertTrue(any("blackout" in r for r in d.reasons))

    def test_orientation_zero_never_shifts_probability(self):
        mod = combine(insider=1.0, macro=1.0)
        market = Market("x", "1", "q", 0.80, liquidity=100000,
                        spread=0.01, price_change_24h=0.0)
        base = decide(market, bankroll=1000, min_edge=0.001)
        neutral = decide(market, bankroll=1000, min_edge=0.001,
                         fundamentals=mod, orientation=0)
        self.assertEqual(base.fair, neutral.fair)
        aligned = decide(market, bankroll=1000, min_edge=0.001,
                         fundamentals=mod, orientation=1)
        self.assertGreater(aligned.fair, base.fair)
        flipped = decide(market, bankroll=1000, min_edge=0.001,
                         fundamentals=mod, orientation=-1)
        # The logged shift flips sign with orientation.
        self.assertTrue(any("fundamental_shift=+" in r for r in aligned.reasons))
        self.assertTrue(any("fundamental_shift=-" in r for r in flipped.reasons))
        self.assertFalse(any("fundamental_shift" in r for r in neutral.reasons))

    def test_modifier_from_inputs_and_unknown_section(self):
        mod = modifier_from_inputs({
            "insider_trades": [
                {"insider": "A", "role": "officer", "code": "P",
                 "shares": 20000, "price": 50.0, "date": "2026-12-20"},
                {"insider": "B", "role": "director", "code": "P",
                 "shares": 5000, "price": 50.0, "date": "2026-12-21"}],
            "macro": {"vix": [13.0, -2.0]},
        }, now=NOW)
        self.assertGreater(mod.prob_shift, 0)
        self.assertFalse(mod.blackout)
        with self.assertRaises(ValueError):
            modifier_from_inputs({"horoscope": []}, now=NOW)


if __name__ == "__main__":
    unittest.main()


class TestContrarian(unittest.TestCase):
    def _crowded_yes(self):
        from agent.fundamentals import CrowdSnapshot, crowding_signal
        return crowding_signal(0.90, 0.12,
                               CrowdSnapshot(180, 60, 0.8))

    def test_crowding_detector(self):
        c = self._crowded_yes()
        self.assertEqual(c.side, "YES")
        self.assertGreaterEqual(c.score, 0.55)
        calm = __import__("agent.fundamentals", fromlist=["x"]).crowding_signal(
            0.55, 0.01)
        self.assertIsNone(calm.side)

    def test_crowded_yes_weak_fundamentals_flags_no(self):
        from agent.fundamentals import assess_contrarian
        a = assess_contrarian(self._crowded_yes(), -0.8, phase="rumour")
        self.assertEqual(a.candidate_side, "NO")
        self.assertLess(a.prob_shift_yes, 0)
        self.assertGreaterEqual(a.prob_shift_yes, -0.03)
        self.assertEqual(a.size_multiplier, 0.75)
        self.assertFalse(a.skip)

    def test_crowded_yes_strong_fundamentals_follow_half_size(self):
        from agent.fundamentals import assess_contrarian
        a = assess_contrarian(self._crowded_yes(), 0.8, phase="rumour")
        self.assertIsNone(a.candidate_side)
        self.assertEqual(a.prob_shift_yes, 0.0)
        self.assertEqual(a.size_multiplier, 0.5)

    def test_fact_in_line_is_neutral_no_fade(self):
        from agent.fundamentals import assess_contrarian
        a = assess_contrarian(self._crowded_yes(), 0.6,
                              phase="fact_in_line", surprise_sign=1)
        self.assertIsNone(a.candidate_side)
        self.assertEqual(a.prob_shift_yes, 0.0)
        self.assertEqual(a.size_multiplier, 0.75)
        self.assertFalse(a.skip)

    def test_surprise_against_crowd_skips_with_crowd_no_chase(self):
        from agent.fundamentals import assess_contrarian
        against = assess_contrarian(self._crowded_yes(), -0.5,
                                    phase="fact_surprise", surprise_sign=-1)
        self.assertTrue(against.skip)
        with_crowd = assess_contrarian(self._crowded_yes(), 0.5,
                                       phase="fact_surprise", surprise_sign=1)
        self.assertFalse(with_crowd.skip)
        self.assertEqual(with_crowd.size_multiplier, 0.5)

    def test_decide_contrarian_end_to_end(self):
        from agent.fundamentals import CrowdSnapshot, combine
        market = Market("x", "1", "q", 0.90, liquidity=100000,
                        spread=0.01, price_change_24h=0.12)
        mod = combine(insider=-1.0, macro=-0.8)
        d = decide(market, bankroll=1000, min_edge=0.001,
                   fundamentals=mod, orientation=1,
                   crowd=CrowdSnapshot(180, 60, 0.8), phase="rumour")
        self.assertTrue(any("contrarian candidate NO" in r
                            for r in d.reasons))
        # orientation 0: no contrarian action (cannot sign the score)
        d0 = decide(market, bankroll=1000, min_edge=0.001,
                    fundamentals=mod, orientation=0,
                    crowd=CrowdSnapshot(180, 60, 0.8), phase="rumour")
        self.assertFalse(any("contrarian" in r for r in d0.reasons))

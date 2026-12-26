import json, unittest
from unittest import mock
from agent.models import Decision
from agent.notify import events_from_decisions, send_webhook

def d(action, codes):
    return Decision(venue="kalshi", market_id="m", question="q?", side="YES",
                    implied=0.9, fair=0.92, edge=0.02, kelly_fraction=0.1,
                    stake=10.0, action=action, reason_codes=codes)

class TestNotify(unittest.TestCase):
    def test_candidate_and_blackout_events_only(self):
        ev = events_from_decisions([d("PAPER_BUY", ["PAPER_BUY"]),
                                    d("SKIP", ["NEWS_BLACKOUT"]),
                                    d("SKIP", ["EDGE_BELOW_THRESHOLD"])])
        self.assertEqual([e["kind"] for e in ev], ["candidate", "blackout"])

    def test_webhook_requires_https(self):
        with self.assertRaises(ValueError):
            send_webhook("http://example.com/hook", [{"kind": "candidate"}])

    def test_webhook_payload_has_no_keys(self):
        captured = {}
        class Resp:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): return False
        def fake_urlopen(req, timeout=None):
            captured["body"] = req.data.decode()
            return Resp()
        with mock.patch("agent.notify.urllib.request.urlopen", fake_urlopen):
            ok = send_webhook("https://example.com/hook",
                              events_from_decisions([d("PAPER_BUY", ["PAPER_BUY"])]))
        self.assertTrue(ok)
        payload = json.loads(captured["body"])
        self.assertEqual(payload["events"][0]["kind"], "candidate")
        self.assertNotIn("key", captured["body"].lower().replace("market_id", ""))

if __name__ == "__main__":
    unittest.main()

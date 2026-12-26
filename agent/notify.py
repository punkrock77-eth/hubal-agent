"""Candidate/blackout notifications: stdout alerts + optional webhook.

What exists, exactly:
- alert lines printed to stdout for PAPER_BUY candidates and
  news-blackout skips (always on in CLI scans, clearly prefixed)
- optional webhook POST of the same events as JSON, only when the
  user passes --webhook-url. HTTPS only, 5s timeout, payload carries
  signal fields only -- never credentials, never order intents with
  keys. A failing webhook never blocks or alters decisions.
No email, SMS, Telegram or push service is built in; point the
webhook at your own relay if you want those.
"""
import json
import urllib.parse
import urllib.request

BLACKOUT_CODES = ("FUNDAMENTAL_BLACKOUT", "BLACKOUT", "NEWS_BLACKOUT")


def events_from_decisions(decisions):
    """[event dict] for candidates and blackout skips."""
    out = []
    for d in decisions:
        codes = d.reason_codes or []
        if d.action == "PAPER_BUY":
            kind = "candidate"
        elif any(c in codes for c in BLACKOUT_CODES) or \
                any("BLACKOUT" in c for c in codes):
            kind = "blackout"
        else:
            continue
        out.append({
            "kind": kind, "venue": d.venue, "market_id": d.market_id,
            "question": d.question[:200], "side": d.side,
            "implied": d.implied, "fair": d.fair, "edge": d.edge,
            "stake": d.stake, "action": d.action,
            "reason_codes": list(codes),
        })
    return out


def print_alerts(events, out=print):
    for e in events:
        out(f"ALERT {e['kind']}: [{e['venue']}] {e['side']} "
            f"implied={e['implied']:.3f} fair={e['fair']:.3f} "
            f"edge={e['edge']:+.3f} stake={e['stake']:.2f} | "
            f"{e['question'][:90]}")
    return len(events)


def send_webhook(url, events, timeout=5):
    """POST events JSON to a user-supplied HTTPS webhook.
    Returns True on 2xx; raises ValueError on a non-HTTPS URL."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise ValueError("webhook URL must be https://...; refusing")
    if not events:
        return True
    body = json.dumps({"source": "hubal-agent", "events": events}).encode()
    req = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Content-Type": "application/json",
                 "User-Agent": "hubal-agent/0.2 (notifications)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return 200 <= resp.status < 300

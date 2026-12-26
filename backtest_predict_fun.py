#!/usr/bin/env python3
"""Hubal backtest, predict.fun mainnet resolved markets, calendar 2026.

Band 79-97% favourite side, same methodology as backtest_2026.py:
entry snapshot = last chance point at or before close-24h, fresh
(point no older than 72h before close), slippage +0.005, fee 1% stake.
Paper only, read-only market data, no orders.

predict.fun specifics, stated honestly:
- Mainnet API requires a free developer-console API key. Provide it via
  PREDICT_FUN_API_KEY env var, or run where the Muse custom.predict-fun
  connector helper exists (used automatically, key never printed).
- Sampling: DEFAULT variant, RESOLVED, sort VOLUME_TOTAL_DESC, first
  15 pages (1,500 markets), resolved in 2026, up to 20 usable per month
  by volume. Liquid-market bias, and many top-volume DEFAULT markets are
  neg-risk submarkets of one category (correlated).
- The API exposes no trading-close field. Close is approximated by the
  PRICE_PROPOSED timestamp from /v1/markets/status-logs (when the outcome
  was proposed), falling back to resolvedAt. Entry is 24h before that.
- chance timeseries y is the Yes chance in percent (verified: series
  settles to 1 when No wins). Only Yes/No markets with clean 1/0 payout.
"""
import json, os, sys, time, urllib.parse, urllib.request
from collections import defaultdict

from real_backtest import analyse, ts

OUT = os.path.join(os.path.dirname(__file__), "data", "backtest_predict_fun_results.json")
MAX_RESPONSE_BYTES = 20_000_000

def get(path):
    # Key from the user's own environment only; never logged or committed.
    key = os.environ.get("PREDICT_FUN_API_KEY")
    if not key:
        raise SystemExit("set PREDICT_FUN_API_KEY (free at developers.predict.fun)")
    if not path.startswith("/"):
        raise ValueError("path must be an api.predict.fun path starting with /")
    req = urllib.request.Request("https://api.predict.fun" + path, method="GET",
        headers={"x-api-key": key, "User-Agent": "hubal-agent/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        body = r.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise ValueError("response too large; refusing to parse")
    return json.loads(body.decode())

def fetch_candidates(pages=15):
    cursor, markets = None, []
    for _ in range(pages):
        q = ("/v1/markets?first=100&status=RESOLVED&marketVariant=DEFAULT"
             "&sort=VOLUME_TOTAL_DESC&includeStats=true")
        if cursor:
            q += "&after=" + urllib.parse.quote(cursor)
        d = get(q)
        markets += d.get("data", [])
        cursor = d.get("cursor")
        if not cursor:
            break
    return [m for m in markets if (m.get("resolvedAt") or "").startswith("2026")]

def close_times(ids):
    out = {}
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        d = get("/v1/markets/status-logs?ids=" + ",".join(str(x) for x in chunk))
        for entry in d.get("data", []):
            logs = entry.get("logs", [])
            proposed = [l["timestamp"] for l in logs if l.get("status") == "PRICE_PROPOSED"]
            if proposed:
                out[entry["marketId"]] = ts(min(proposed))
        time.sleep(0.3)
    return out

def main(per_month=20):
    cands = fetch_candidates()
    print(f"candidates resolved 2026 in top-volume pages: {len(cands)}", flush=True)
    by_month = defaultdict(list)
    for m in cands:  # already volume-desc order
        outs = m.get("outcomes") or []
        if [o.get("name") for o in outs] != ["Yes", "No"]:
            continue
        payouts = sorted(o.get("payoutPerShare") or 0 for o in outs)
        if payouts != [0.0, 1.0]:
            continue
        if ts(m["resolvedAt"]) - ts(m["createdAt"]) < 48 * 3600:
            continue
        by_month[m["resolvedAt"][:7]].append(m)
    closes = close_times([m["id"] for ms in by_month.values() for m in ms])
    rows, scanned = [], 0
    for month in sorted(by_month):
        got = 0
        for m in by_month[month]:
            if got >= per_month:
                break
            scanned += 1
            close = closes.get(m["id"], ts(m["resolvedAt"]))
            created = ts(m["createdAt"])
            if close - created < 48 * 3600:
                continue
            frm, to = int(close - 96 * 3600), int(close)
            try:
                d = get(f"/v1/markets/{m['id']}/timeseries?metric=chance&resolution=1h"
                        f"&from={frm}&to={to}&limit=250")
            except Exception:
                continue
            series = [(p["x"], p["y"] / 100.0) for p in (d.get("data") or {}).get("series", [])]
            entry_pts = [(t, p) for t, p in series
                         if created <= t <= close - 24 * 3600 and 0.02 < p < 0.98
                         and close - t <= 72 * 3600]
            if not entry_pts:
                continue
            t_entry, p_entry = entry_pts[-1]
            prior = [p for t, p in series if t <= t_entry - 24 * 3600]
            rows.append({"venue": "predict.fun", "id": str(m["id"]),
                         "question": m.get("title", ""), "created": created,
                         "close": close, "entry_ts": t_entry, "entry_yes": p_entry,
                         "resolved_yes": (m.get("resolution") or {}).get("name") == "Yes",
                         "volume": (m.get("stats") or {}).get("volumeTotalUsd") or 0,
                         "spread": None,
                         "chg24": (p_entry - prior[-1]) if prior else 0.0})
            got += 1
            time.sleep(0.25)
        print(f"predict.fun {month}: {got} usable", flush=True)
    result = analyse(rows)
    result["meta"] = {"candidates_resolved_2026_top_volume_pages": len(cands),
                      "candidates_scanned_for_entry": scanned,
                      "sampling": "DEFAULT RESOLVED VOLUME_TOTAL_DESC first 15 pages, "
                                  "resolved 2026, max 20 usable/month by volume, "
                                  "duration>=48h, Yes/No clean payout",
                      "close_proxy": "PRICE_PROPOSED status-log timestamp, fallback resolvedAt"}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump({"rows": rows, "result": result}, open(OUT, "w"), indent=1)
    print(json.dumps(result, indent=1))

if __name__ == "__main__":
    main()

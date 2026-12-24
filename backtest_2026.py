#!/usr/bin/env python3
"""Hubal backtest, live 2026 data, all venues with public history.

Separate from real_backtest.py (earliest-history sample); this one samples
markets that closed in calendar 2026 (through 24 Dec 2026, run date).
Entry snapshot: last public price at or before close-24h.
Band: favourite-side probability 0.79-0.97.
Costs (uniform, conservative, stated): slippage +0.005 on entry price,
fee 1% of stake. Paper only; no keys, no orders.

Sampling (stated biases):
- Polymarket: per month of 2026, top-volume closed binary markets
  (Gamma order=volumeNum desc), up to 20 usable/month. Liquid-market bias.
- Kalshi: KXHIGHNY historical series (same series as earliest-history
  backtest, for comparability), close in 2026, stride-sampled across the
  year. Same-day strikes are correlated; effective sample is smaller.
- Opinion Labs: resolved binary markets, pages stride-sampled across the
  whole resolved list, cutoff in 2026.
- predict.fun: handled by backtest_predict_fun.py (mainnet API needs a
  free developer-console API key); this script reports it as 0.
"""
import json, math, os, time, urllib.parse
from datetime import datetime, timezone

from real_backtest import analyse, curl_json, get_json, ts

CACHE = os.path.join(os.path.dirname(__file__), "data", "backtest_2026_cache.json")
Y2026 = (1767225600, 1798761600)  # 2026-01-01 .. 2027-01-01 UTC


def fetch_polymarket_2026(per_month=20):
    rows, scanned = [], 0
    for month in range(1, 13):
        start = f"2026-{month:02d}-01"
        end = f"2026-{month + 1:02d}-01" if month < 12 else "2026-12-25"
        params = {"closed": "true", "order": "volumeNum", "ascending": "false",
                  "limit": 100, "end_date_min": start, "end_date_max": end}
        markets = get_json("https://gamma-api.polymarket.com/markets?" +
                           urllib.parse.urlencode(params))
        got = 0
        for m in markets:
            if got >= per_month:
                break
            scanned += 1
            try:
                outs = json.loads(m["outcomes"]); toks = json.loads(m["clobTokenIds"])
                prices = [float(x) for x in json.loads(m["outcomePrices"])]
                vol = float(m.get("volume") or 0)
            except Exception:
                continue
            if outs != ["Yes", "No"] or vol < 10000:
                continue
            if not (prices[0] > 0.99 or prices[0] < 0.01):
                continue
            end_ts = ts(m["endDate"]); created = ts(m["createdAt"])
            if end_ts - created < 48 * 3600:
                continue
            try:
                d = get_json("https://data-api.polymarket.com/v2/prices-history?" +
                             urllib.parse.urlencode({"token_id": toks[0], "interval": "max", "fidelity": 60}))
            except Exception:
                continue
            hist = [(h["timestamp"], float(h["price"])) for h in d.get("data", [])]
            entry_pts = [(t, p) for t, p in hist
                         if created <= t <= end_ts - 24 * 3600 and 0.02 < p < 0.98
                         and end_ts - t <= 72 * 3600]  # snapshot must be fresh, not months stale
            if not entry_pts:
                continue
            t_entry, p_entry = entry_pts[-1]
            prior = [p for t, p in hist if t <= t_entry - 24 * 3600]
            rows.append({"venue": "polymarket", "id": str(m["id"]),
                         "question": m.get("question", ""), "created": created,
                         "close": end_ts, "entry_ts": t_entry, "entry_yes": p_entry,
                         "resolved_yes": prices[0] > 0.99, "volume": vol,
                         "spread": None,
                         "chg24": (p_entry - prior[-1]) if prior else 0.0})
            got += 1
            time.sleep(0.1)
        print(f"polymarket 2026-{month:02d}: {got} usable", flush=True)
    rows.sort(key=lambda r: r["close"])
    return rows, {"markets_scanned": scanned,
                  "note": "Gamma closed binary Yes/No, endDate in 2026 by month, "
                          "order=volumeNum desc, up to 20 usable/month, volume>=10000, "
                          "duration>=48h, entry point within 72h of close (fresh T-24 snapshot); liquid-market bias stated"}


def fetch_kalshi_2026(target_candidates=320):
    cursor, all_markets = None, []
    while True:
        p = {"limit": 1000, "series_ticker": "KXHIGHNY"}
        if cursor:
            p["cursor"] = cursor
        d = get_json("https://external-api.kalshi.com/trade-api/v2/historical/markets?" +
                     urllib.parse.urlencode(p))
        ms = d.get("markets", [])
        all_markets += ms
        cursor = d.get("cursor")
        if not cursor or not ms:
            break
        time.sleep(0.3)
    in2026 = [m for m in all_markets
              if (m.get("result") or "").lower() in ("yes", "no")
              and Y2026[0] <= ts(m["close_time"]) < Y2026[1]]
    in2026.sort(key=lambda m: m["close_time"])
    stride = len(in2026) / target_candidates
    sample = [in2026[min(len(in2026) - 1, int(i * stride))]
              for i in range(min(target_candidates, len(in2026)))]
    rows = []
    for m in sample:
        start = int(ts(m["open_time"])) - 3600
        end = int(ts(m["close_time"]))
        u = (f"https://external-api.kalshi.com/trade-api/v2/historical/markets/"
             f"{m['ticker']}/candlesticks?" +
             urllib.parse.urlencode({"start_ts": start, "end_ts": end,
                                     "period_interval": 60}))
        try:
            candles = get_json(u).get("candlesticks", [])
        except Exception:
            continue
        entry = None
        for c in candles:
            if c["end_period_ts"] > end - 24 * 3600:
                continue
            bid = c.get("yes_bid", {}).get("close")
            ask = c.get("yes_ask", {}).get("close")
            if bid is None or ask is None:
                continue
            bid, ask = float(bid), float(ask)
            if not (0 < bid <= ask < 1) or ask - bid > 0.30:
                continue
            entry = (c["end_period_ts"], (bid + ask) / 2, ask - bid)
        if not entry or not (0.02 < entry[1] < 0.98):
            continue
        rows.append({"venue": "kalshi", "id": m["ticker"],
                     "question": m.get("title", ""), "created": ts(m["open_time"]),
                     "close": end, "entry_ts": entry[0], "entry_yes": entry[1],
                     "resolved_yes": m["result"].lower() == "yes",
                     "volume": float(m.get("volume_fp") or m.get("volume") or 0),
                     "spread": entry[2], "chg24": 0.0})
        time.sleep(0.05)
    return rows, {"series_2026_settled": len(in2026), "stride": round(stride, 2),
                  "candidates": len(sample),
                  "note": "KXHIGHNY only (comparable with earliest-history run); "
                          "same-day strikes correlated, effective sample smaller"}


def fetch_opinion_2026(target_candidates=320):
    d = curl_json("https://openapi.opinion.trade/openapi/market?limit=1&status=resolved&marketType=0")
    total = d["result"]["total"]
    last_page = (total + 19) // 20
    markets = []
    for page in range(1, last_page + 1, 4):
        d = curl_json("https://openapi.opinion.trade/openapi/market?" +
                      urllib.parse.urlencode({"limit": 20, "page": page,
                                              "status": "resolved", "marketType": 0,
                                              "sortBy": 1}))
        markets += d["result"]["list"]
        time.sleep(0.15)
    markets = [m for m in markets if float(m.get("volume") or 0) > 0
               and m["resultTokenId"] in (m["yesTokenId"], m["noTokenId"])
               and m["cutoffAt"] - m["createdAt"] >= 48 * 3600
               and Y2026[0] <= m["cutoffAt"] < Y2026[1]]
    markets.sort(key=lambda m: m["cutoffAt"])
    stride = len(markets) / target_candidates if markets else 1
    sample = [markets[min(len(markets) - 1, int(i * stride))]
              for i in range(min(target_candidates, len(markets)))]
    rows = []
    for m in sample:
        try:
            d = curl_json("https://openapi.opinion.trade/openapi/token/price-history?" +
                          urllib.parse.urlencode({"token_id": m["yesTokenId"],
                                                  "interval": "1h",
                                                  "start_at": m["createdAt"],
                                                  "end_at": m["cutoffAt"]}))
            hist = [(h["t"], float(h["p"])) for h in d["result"]["history"]]
        except Exception:
            continue
        entry_pts = [(t, p) for t, p in hist
                     if m["createdAt"] <= t <= m["cutoffAt"] - 24 * 3600
                     and t <= time.time()  # exclude future-dated backfill points
                     and m["cutoffAt"] - t <= 72 * 3600
                     and 0.02 < p < 0.98]
        if not entry_pts:
            continue
        t_entry, p_entry = max(entry_pts)
        prior = [p for t, p in hist if t <= t_entry - 24 * 3600]
        rows.append({"venue": "opinion", "id": str(m["marketId"]),
                     "question": m.get("marketTitle", ""), "created": m["createdAt"],
                     "close": m["cutoffAt"], "entry_ts": t_entry,
                     "entry_yes": p_entry,
                     "resolved_yes": m["resultTokenId"] == m["yesTokenId"],
                     "volume": float(m["volume"]), "spread": None,
                     "chg24": (p_entry - prior[-1]) if prior else 0.0})
        time.sleep(0.05)
    return rows, {"resolved_binary_total": total, "pages_sampled": len(range(1, last_page + 1, 4)),
                  "candidates_2026": len(markets), "stride": round(stride, 2),
                  "note": "openapi.opinion.trade public, no API key; pages stride-sampled "
                          "across resolved list, cutoff in 2026, duration>=48h"}


def band_stats(rows):
    band = []
    for r in rows:
        p = r["entry_yes"]
        side_yes = p >= 0.5
        prob = p if side_yes else 1 - p
        won = r["resolved_yes"] if side_yes else not r["resolved_yes"]
        if 0.79 <= prob <= 0.97:
            band.append((prob, won))
    if not band:
        return {"n": 0}
    exp = sum(p for p, _ in band) / len(band)
    real = sum(w for _, w in band) / len(band)
    se = math.sqrt(exp * (1 - exp) / len(band))
    return {"n": len(band), "expected": round(exp, 4), "realized": round(real, 4),
            "gap_pp": round((real - exp) * 100, 2), "se_pp": round(se * 100, 2),
            "z": round((real - exp) / se, 2) if se else None}


def main():
    data = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    for name, fn in [("polymarket", fetch_polymarket_2026),
                     ("kalshi", fetch_kalshi_2026),
                     ("opinion", fetch_opinion_2026)]:
        if name in data:
            continue
        print("fetching", name, flush=True)
        rows, meta = fn()
        data[name] = {"rows": rows, "meta": meta}
        print(name, len(rows), meta, flush=True)
        json.dump(data, open(CACHE, "w"))
    out = {}
    for name in ["polymarket", "kalshi", "opinion"]:
        out[name] = {"meta": data[name]["meta"], "band_stats": band_stats(data[name]["rows"]),
                     **analyse(data[name]["rows"])}
    # predicted.gg: prediction class closed (not_licensed), zero public
    # prediction events, checked 24 Dec 2026. n=0 is a data fact.
    out["predicted_gg"] = {"usable_markets": 0,
                           "note": "prediction class closed (not_licensed); "
                                   "zero prediction events in public feed; "
                                   "checked 24 Dec 2026"}
    print(json.dumps(out, indent=1))
    json.dump(out, open(os.path.join(os.path.dirname(__file__), "data",
                                     "backtest_2026_results.json"), "w"), indent=1)


if __name__ == "__main__":
    main()

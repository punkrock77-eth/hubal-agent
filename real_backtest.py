#!/usr/bin/env python3
"""Real-data backtest from each venue's earliest retrievable history.

Entry snapshot: last public price point at or before close-24h.
Band: favourite-side probability 0.79-0.97.
Costs (uniform, conservative, stated): slippage +0.005 on entry price,
fee 1% of stake. Paper only; no keys, no orders.
"""
import json, math, os, time, urllib.parse, urllib.request
from datetime import datetime, timezone

from agent.models import Market
from agent.strategy import decide, kelly

CACHE = os.path.join(os.path.dirname(__file__), "data", "real_cache.json")
UA = {"User-Agent": "hubal-agent/0.2 paper-only", "Accept-Encoding": "identity"}


ALLOWED_HOSTS = {"gamma-api.polymarket.com", "data-api.polymarket.com",
                 "external-api.kalshi.com", "openapi.opinion.trade"}
MAX_RESPONSE_BYTES = 20_000_000


def get_json(url, retries=4):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        raise ValueError(f"refusing non-allowlisted URL: {parts.scheme}://{parts.hostname}")
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=40) as r:
                body = r.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES:
                raise ValueError("response too large; refusing to parse")
            return json.loads(body.decode())
        except Exception:
            if i == retries - 1:
                raise
            time.sleep(1.5 * (i + 1))


# Formerly shelled out to curl; now the same hardened urllib path.
curl_json = get_json


def ts(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


# ---------------- Polymarket: earliest price-history era ----------------
def fetch_polymarket(target=150):
    rows, seen, offset = [], 0, 0
    while len(rows) < target and offset < 600:
        params = {"closed": "true", "order": "createdAt", "ascending": "true",
                  "limit": 100, "offset": offset,
                  "end_date_min": "2023-01-01", "end_date_max": "2023-12-31"}
        markets = get_json("https://gamma-api.polymarket.com/markets?" + urllib.parse.urlencode(params))
        if not markets:
            break
        for m in markets:
            seen += 1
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
            end = ts(m["endDate"]); created = ts(m["createdAt"])
            if end - created < 48 * 3600:
                continue
            d = get_json("https://data-api.polymarket.com/v2/prices-history?" +
                         urllib.parse.urlencode({"token_id": toks[0], "interval": "max"}))
            hist = [(h["timestamp"], float(h["price"])) for h in d.get("data", [])]
            entry_pts = [(t, p) for t, p in hist if created <= t <= end - 24 * 3600 and 0.02 < p < 0.98]
            if not entry_pts:
                continue
            t_entry, p_entry = entry_pts[-1]
            # 24h momentum from history if available
            prior = [p for t, p in hist if t <= t_entry - 24 * 3600]
            rows.append({"venue": "polymarket", "id": str(m["id"]), "question": m.get("question", ""),
                         "created": created, "close": end, "entry_ts": t_entry,
                         "entry_yes": p_entry, "resolved_yes": prices[0] > 0.99,
                         "volume": vol, "spread": None,
                         "chg24": (p_entry - prior[-1]) if prior else 0.0})
            if len(rows) >= target:
                break
        offset += 100
    rows.sort(key=lambda r: r["close"])
    return rows, {"markets_scanned": seen,
                  "note": "Gamma closed binary Yes/No, endDate in 2023, createdAt ascending, volume>=10000; "
                          "2020-2022 markets return empty price history from data-api v2 (AMM era)"}


# ---------------- Kalshi: earliest series history ----------------
def fetch_kalshi(target=250):
    # Paginate KXHIGHNY historical to the end to reach the oldest markets,
    # then take the chronologically first `target`.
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
    all_markets = [m for m in all_markets if (m.get("result") or "").lower() in ("yes", "no")]
    all_markets.sort(key=lambda m: m["close_time"])
    rows = []
    for m in all_markets[:target]:
        start = int(ts(m["open_time"])) - 3600
        end = int(ts(m["close_time"]))
        u = (f"https://external-api.kalshi.com/trade-api/v2/historical/markets/{m['ticker']}/candlesticks?" +
             urllib.parse.urlencode({"start_ts": start, "end_ts": end, "period_interval": 60}))
        try:
            candles = get_json(u).get("candlesticks", [])
        except Exception:
            continue
        entry = None
        for c in candles:
            if c["end_period_ts"] > end - 24 * 3600:
                continue
            bid = c.get("yes_bid", {}).get("close"); ask = c.get("yes_ask", {}).get("close")
            if bid is None or ask is None:
                continue
            bid, ask = float(bid), float(ask)
            if not (0 < bid <= ask < 1) or ask - bid > 0.30:
                continue
            entry = (c["end_period_ts"], (bid + ask) / 2, ask - bid)
        if not entry or not (0.02 < entry[1] < 0.98):
            continue
        rows.append({"venue": "kalshi", "id": m["ticker"], "question": m.get("title", ""),
                     "created": ts(m["open_time"]), "close": end, "entry_ts": entry[0],
                     "entry_yes": entry[1], "resolved_yes": m["result"].lower() == "yes",
                     "volume": float(m.get("volume_fp") or m.get("volume") or 0),
                     "spread": entry[2], "chg24": 0.0})
    return rows, {"series_total_settled": len(all_markets),
                  "oldest_series_market": all_markets[0]["ticker"] + " " + all_markets[0]["close_time"],
                  "note": "KXHIGHNY (NYC high temp) is the earliest retrievable Kalshi series; "
                          "strikes of same day are correlated"}


# ---------------- Opinion: earliest resolved ----------------
def fetch_opinion(target=200):
    d = curl_json("https://openapi.opinion.trade/openapi/market?limit=1&status=resolved&marketType=0")
    total = d["result"]["total"]
    last_page = (total + 19) // 20
    markets, page = [], last_page
    while len(markets) < target + 80 and page >= 1:
        d = curl_json("https://openapi.opinion.trade/openapi/market?" + urllib.parse.urlencode(
            {"limit": 20, "page": page, "status": "resolved", "marketType": 0, "sortBy": 1}))
        markets += d["result"]["list"]
        page -= 1
        time.sleep(0.2)
    markets = [m for m in markets if float(m.get("volume") or 0) > 0
               and m["resultTokenId"] in (m["yesTokenId"], m["noTokenId"])
               and m["cutoffAt"] - m["createdAt"] >= 48 * 3600]
    markets.sort(key=lambda m: m["createdAt"])
    rows = []
    for m in markets:
        if len(rows) >= target:
            break
        try:
            d = curl_json("https://openapi.opinion.trade/openapi/token/price-history?" + urllib.parse.urlencode(
                {"token_id": m["yesTokenId"], "interval": "1h",
                 "start_at": m["createdAt"], "end_at": m["cutoffAt"]}))
            hist = [(h["t"], float(h["p"])) for h in d["result"]["history"]]
        except Exception:
            continue
        entry_pts = [(t, p) for t, p in hist if m["createdAt"] <= t <= m["cutoffAt"] - 24 * 3600
                     and 0.02 < p < 0.98]
        if not entry_pts:
            continue
        t_entry, p_entry = max(entry_pts)
        prior = [p for t, p in hist if t <= t_entry - 24 * 3600]
        rows.append({"venue": "opinion", "id": str(m["marketId"]), "question": m.get("marketTitle", ""),
                     "created": m["createdAt"], "close": m["cutoffAt"], "entry_ts": t_entry,
                     "entry_yes": p_entry, "resolved_yes": m["resultTokenId"] == m["yesTokenId"],
                     "volume": float(m["volume"]), "spread": None,
                     "chg24": (p_entry - prior[-1]) if prior else 0.0})
    return rows, {"resolved_binary_total": total,
                  "note": "openapi.opinion.trade public endpoints answered without API key; "
                          "earliest resolved markets are Oct 2025 (venue launch era)"}


# ---------------- analysis ----------------
SLIPPAGE = 0.005
FEE_PCT = 0.01


def trade_pnl(stake, price, won):
    eff = min(0.99, price + SLIPPAGE)
    shares = stake / eff
    return (shares - stake if won else -stake) - FEE_PCT * stake


def analyse(rows):
    # favourite-side calibration in 79-97 band
    band = []
    for r in rows:
        p = r["entry_yes"]
        side_yes = p >= 0.5
        prob = p if side_yes else 1 - p
        won = r["resolved_yes"] if side_yes else not r["resolved_yes"]
        if 0.79 <= prob <= 0.97:
            band.append((prob, won))
    buckets = []
    for lo in [0.79, 0.82, 0.85, 0.88, 0.91, 0.94]:
        hi = lo + 0.03
        b = [(p, w) for p, w in band if lo <= p < hi or (hi >= 0.97 and p == 0.97)]
        if not b:
            buckets.append({"bucket": f"{lo:.0%}-{hi:.0%}", "n": 0})
            continue
        exp = sum(p for p, _ in b) / len(b)
        real = sum(w for _, w in b) / len(b)
        ev = real * (1 / exp - 1) - (1 - real)  # per $1 stake at avg price, before costs
        # Wilson 95% lower bound: small buckets that went 5/5 must not print
        # Kelly 1.0. Sizing from the lower bound, not the point estimate.
        zc, n = 1.96, len(b)
        den = 1 + zc * zc / n
        centre = (real + zc * zc / (2 * n)) / den
        half = zc * math.sqrt(real * (1 - real) / n + zc * zc / (4 * n * n)) / den
        p_low = max(0.0, centre - half)
        buckets.append({"bucket": f"{lo:.0%}-{hi:.0%}", "n": len(b),
                        "expected_win_rate": round(exp, 4), "realized_win_rate": round(real, 4),
                        "gap_pp": round((real - exp) * 100, 2),
                        "implied_odds": round(1 / exp, 3),
                        "fair_odds_from_realized": round(1 / real, 3) if real else None,
                        "ev_per_1_stake_before_costs": round(ev, 4),
                        "wilson95_lower_win_rate": round(p_low, 4),
                        "kelly_from_wilson_lower": round(kelly(p_low, exp), 4)})
    # flat $10 favourite-in-band strategy, with costs
    flat_pnl = sum(trade_pnl(10.0, p, w) for p, w in band)
    # agent strategy, unfiltered vs band-filtered
    def run_strategy(band_only):
        equity = peak = 1000.0; max_dd = 0.0; trades = wins = 0; pnl = 0.0
        for r in sorted(rows, key=lambda x: x["close"]):
            m = Market(r["venue"], r["id"], r["question"], r["entry_yes"],
                       volume=max(r["volume"], 100000), liquidity=100000,
                       spread=r["spread"], price_change_24h=r["chg24"])
            d = decide(m, bankroll=equity)
            if d.action != "PAPER_BUY":
                continue
            if band_only and not (0.79 <= d.implied <= 0.97):
                continue
            won = (d.side == "YES") == r["resolved_yes"]
            tp = trade_pnl(d.stake, d.implied, won)
            equity += tp; pnl += tp; trades += 1; wins += int(won)
            peak = max(peak, equity); max_dd = max(max_dd, (peak - equity) / peak)
        return {"trades": trades, "wins": wins,
                "win_rate": round(wins / trades, 4) if trades else None,
                "pnl": round(pnl, 2), "final_equity": round(equity, 2),
                "max_drawdown_pct": round(max_dd * 100, 2)}
    brier_yes = (sum((r["entry_yes"] - (1.0 if r["resolved_yes"] else 0.0)) ** 2 for r in rows) / len(rows)) if rows else None
    return {
        "usable_markets": len(rows),
        "date_range_close": [datetime.fromtimestamp(min(r["close"] for r in rows), timezone.utc).date().isoformat(),
                             datetime.fromtimestamp(max(r["close"] for r in rows), timezone.utc).date().isoformat()] if rows else None,
        "entry_date_range": [datetime.fromtimestamp(min(r["entry_ts"] for r in rows), timezone.utc).date().isoformat(),
                             datetime.fromtimestamp(max(r["entry_ts"] for r in rows), timezone.utc).date().isoformat()] if rows else None,
        "brier_yes_side": round(brier_yes, 4) if brier_yes is not None else None,
        "band_79_97": {
            "n": len(band),
            "expected_win_rate": round(sum(p for p, _ in band) / len(band), 4) if band else None,
            "realized_win_rate": round(sum(w for _, w in band) / len(band), 4) if band else None,
            "gap_pp": round((sum(w for _, w in band) / len(band) - sum(p for p, _ in band) / len(band)) * 100, 2) if band else None,
            "se_pp": round(math.sqrt((sum(p for p, _ in band) / len(band)) * (1 - sum(p for p, _ in band) / len(band)) / len(band)) * 100, 2) if band else None,
            "z": round((sum(w for _, w in band) / len(band) - sum(p for p, _ in band) / len(band)) / math.sqrt((sum(p for p, _ in band) / len(band)) * (1 - sum(p for p, _ in band) / len(band)) / len(band)), 2) if band else None,
            "flat_10_favourite_pnl_with_costs": round(flat_pnl, 2),
            "buckets": buckets},
        "agent_unfiltered": run_strategy(False),
        "agent_band_79_97": run_strategy(True),
    }


def main():
    if os.path.exists(CACHE):
        data = json.load(open(CACHE))
    else:
        data = {}
        for name, fn in [("polymarket", fetch_polymarket), ("kalshi", fetch_kalshi), ("opinion", fetch_opinion)]:
            print("fetching", name, flush=True)
            rows, meta = fn()
            data[name] = {"rows": rows, "meta": meta}
            print(name, len(rows), meta, flush=True)
        json.dump(data, open(CACHE, "w"))
    out = {}
    for name in ["polymarket", "kalshi", "opinion"]:
        out[name] = {"meta": data[name]["meta"], **analyse(data[name]["rows"])}
    print(json.dumps(out, indent=1))
    json.dump(out, open(os.path.join(os.path.dirname(__file__), "data", "real_backtest_results.json"), "w"), indent=1)


if __name__ == "__main__":
    main()

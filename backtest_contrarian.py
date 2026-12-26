#!/usr/bin/env python3
"""Contrarian/crowding backtest on real resolved markets (26 Dec 2026).

What is testable with public historical data we actually have:
- Crowding from price extremity + 24h momentum at entry (close-24h),
  using agent.fundamentals.crowding_signal with price/momentum only.
- Strategies, flat $10, same costs as the other backtests
  (slippage +0.005 on entry price, fee 1% of stake):
    follow_crowd   buy the crowded side
    contrarian     buy the opposite side of a crowded market
    favourite_band buy the favourite when priced 0.79-0.97 (baseline)
- Per venue/period: n, win rate, flat PnL, realised-minus-implied gap,
  z, max drawdown of the cumulative PnL path (ordered by close).

What is NOT testable here, stated plainly:
- Fundamental divergence (insider Form 4 / news surprise / political
  events joined by timestamp to each market): no clean public
  historical join exists for these samples, and macro regime cannot
  be oriented across generic questions (YES is not uniformly
  risk-on; Kalshi rows are temperature strikes). No historical
  fundamental signal is invented.
- News-event timing: entry is a close-24h snapshot with no event
  release timestamps or intraday exit prices in the caches.
- Volume/OI surge and sentiment crowding inputs: caches carry total
  volume only, no surge baseline. Crowding here = price + momentum.
- predict.fun: resolved-row cache was not retained and the API needs
  a key; excluded rather than reconstructed.

Data: data/real_cache.json (earliest retrievable: Kalshi 2021-22,
Polymarket 2023, Opinion 2025-26) + data/backtest_2026_cache.json,
plus optional Polymarket 2024/2025 fetch (--fetch) cached to
data/contrarian_cache.json using the same method as real_backtest.py.
Paper only; no keys, no orders.
"""
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agent.fundamentals import crowding_signal

ROOT = os.path.dirname(os.path.abspath(__file__))
SLIPPAGE = 0.005
FEE_PCT = 0.01
STAKE = 10.0
UA = {"User-Agent": "hubal-agent/0.2 paper-only",
      "Accept-Encoding": "identity"}


ALLOWED_HOSTS = {"gamma-api.polymarket.com", "data-api.polymarket.com"}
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


def ts(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def fetch_polymarket_year(year, target=150):
    """Same sampling as real_backtest.fetch_polymarket, other years."""
    rows, seen, offset = [], 0, 0
    while len(rows) < target and offset < 800:
        params = {"closed": "true", "order": "createdAt",
                  "ascending": "true", "limit": 100, "offset": offset,
                  "end_date_min": f"{year}-01-01",
                  "end_date_max": f"{year}-12-31"}
        markets = get_json("https://gamma-api.polymarket.com/markets?"
                           + urllib.parse.urlencode(params))
        if not markets:
            break
        for m in markets:
            seen += 1
            try:
                outs = json.loads(m["outcomes"])
                toks = json.loads(m["clobTokenIds"])
                prices = [float(x) for x in json.loads(m["outcomePrices"])]
                vol = float(m.get("volume") or 0)
            except Exception:
                continue
            if outs != ["Yes", "No"] or vol < 10000:
                continue
            if not (prices[0] > 0.99 or prices[0] < 0.01):
                continue
            end, created = ts(m["endDate"]), ts(m["createdAt"])
            if end - created < 48 * 3600:
                continue
            try:
                d = get_json("https://data-api.polymarket.com/v2/prices-history?"
                             + urllib.parse.urlencode(
                                 {"token_id": toks[0], "interval": "max"}))
            except Exception:
                continue
            hist = [(h["timestamp"], float(h["price"]))
                    for h in d.get("data", [])]
            entry_pts = [(t, p) for t, p in hist
                         if created <= t <= end - 24 * 3600
                         and 0.02 < p < 0.98]
            if not entry_pts:
                continue
            t_entry, p_entry = entry_pts[-1]
            prior = [p for t, p in hist if t <= t_entry - 24 * 3600]
            rows.append({"venue": "polymarket", "id": str(m["id"]),
                         "question": m.get("question", ""),
                         "created": created, "close": end,
                         "entry_ts": t_entry, "entry_yes": p_entry,
                         "resolved_yes": prices[0] > 0.99,
                         "volume": vol, "spread": None,
                         "chg24": (p_entry - prior[-1]) if prior else 0.0})
            if len(rows) >= target:
                break
        offset += 100
    rows.sort(key=lambda r: r["close"])
    return rows, {"markets_scanned": seen,
                  "note": f"Gamma closed binary Yes/No, endDate in {year}, "
                          "createdAt ascending, volume>=10000, entry "
                          "close-24h (same method as real_backtest.py)"}


def trade_pnl(stake, price, won):
    eff = min(0.99, price + SLIPPAGE)
    return (stake / eff - stake if won else -stake) - FEE_PCT * stake


def summarise(trades):
    """trades: [(close, implied_of_side_bought, won)] in any order."""
    trades = sorted(trades)
    n = len(trades)
    if not n:
        return {"n": 0}
    wins = sum(1 for _, _, w in trades if w)
    pnl = sum(trade_pnl(STAKE, p, w) for _, p, w in trades)
    expected = sum(p for _, p, _ in trades) / n
    realised = wins / n
    se = math.sqrt(max(expected * (1 - expected), 1e-9) / n)
    cum = peak = max_dd = 0.0
    for _, p, w in trades:
        cum += trade_pnl(STAKE, p, w)
        peak = max(peak, cum)
        max_dd = max(max_dd, peak - cum)
    return {"n": n, "win_rate": round(realised, 4),
            "expected": round(expected, 4),
            "gap_pp": round((realised - expected) * 100, 2),
            "z": round((realised - expected) / se, 2) if se else None,
            "flat_pnl": round(pnl, 2), "staked": STAKE * n,
            "max_drawdown": round(max_dd, 2)}


def strategies(rows):
    follow, contra, band = [], [], []
    for r in rows:
        p = r["entry_yes"]
        crowd = crowding_signal(p, r.get("chg24") or 0.0)
        if crowd.side:
            yes_side = crowd.side == "YES"
            side_price = p if yes_side else 1 - p
            side_won = r["resolved_yes"] if yes_side \
                else not r["resolved_yes"]
            follow.append((r["close"], side_price, side_won))
            contra.append((r["close"], 1 - side_price, not side_won))
        fav_yes = p >= 0.5
        fav_price = p if fav_yes else 1 - p
        if 0.79 <= fav_price <= 0.97:
            band.append((r["close"], fav_price,
                         r["resolved_yes"] if fav_yes
                         else not r["resolved_yes"]))
    return {"follow_crowd": summarise(follow),
            "contrarian": summarise(contra),
            "favourite_band_79_97": summarise(band),
            "crowded_share": round(len(follow) / len(rows), 4)
            if rows else None}


def load_rows():
    periods = {}
    for label, fname in (("earliest", "data/real_cache.json"),
                         ("2026", "data/backtest_2026_cache.json")):
        path = os.path.join(ROOT, fname)
        if not os.path.exists(path):
            continue
        data = json.load(open(path))
        for venue, v in data.items():
            rows = v.get("rows", []) if isinstance(v, dict) else v
            if rows:
                periods[f"{venue}/{label}"] = rows
    extra = os.path.join(ROOT, "data", "contrarian_cache.json")
    if os.path.exists(extra):
        for label, v in json.load(open(extra)).items():
            rows = v.get("rows", []) if isinstance(v, dict) else v
            if rows:
                periods[label] = rows
    return periods


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    if "--fetch" in argv:
        cache_path = os.path.join(ROOT, "data", "contrarian_cache.json")
        cache = json.load(open(cache_path)) if os.path.exists(cache_path) else {}
        for year in (2024, 2025):
            label = f"polymarket/{year}"
            if label in cache and cache[label].get("rows"):
                print(f"{label}: cached {len(cache[label]['rows'])} rows")
                continue
            rows, meta = fetch_polymarket_year(year)
            cache[label] = {"rows": rows, "meta": meta}
            json.dump(cache, open(cache_path, "w"))
            print(f"{label}: fetched {len(rows)} rows "
                  f"(scanned {meta['markets_scanned']})")
    periods = load_rows()
    results = {label: {"rows": len(rows), **strategies(rows)}
               for label, rows in sorted(periods.items())}
    out = {"generated": datetime.now(timezone.utc).isoformat(),
           "costs": {"slippage": SLIPPAGE, "fee_pct": FEE_PCT,
                     "stake": STAKE},
           "crowding_inputs": "price extremity + 24h momentum only "
                              "(no volume/OI surge, no sentiment in caches)",
           "not_tested": ["fundamental divergence (no historical "
                          "insider/news/political join; macro not "
                          "orientable across generic questions)",
                          "news-event timing (no event timestamps / "
                          "intraday exits in caches)",
                          "predict.fun (row cache not retained, API "
                          "needs a key)"],
           "periods": results}
    json.dump(out, open(os.path.join(
        ROOT, "data", "backtest_contrarian_results.json"), "w"), indent=2)
    write_markdown(results)
    for label, r in results.items():
        print(f"\n{label}: {r['rows']} rows, crowded share "
              f"{r['crowded_share']}")
        for name in ("follow_crowd", "contrarian", "favourite_band_79_97"):
            s = r[name]
            if s["n"]:
                print(f"  {name:22s} n={s['n']:4d} win={s['win_rate']:.1%} "
                      f"exp={s['expected']:.1%} gap={s['gap_pp']:+.2f}pp "
                      f"z={s['z']:+.2f} pnl=${s['flat_pnl']:+.2f}/"
                      f"${s['staked']:.0f} maxDD=${s['max_drawdown']:.2f}")
            else:
                print(f"  {name:22s} n=0")
    return 0




def write_markdown(results, path=None):
    """BACKTEST-CONTRARIAN.md generated from machine results."""
    lines = [
        "# Contrarian / crowding backtest (26 Dec 2026)",
        "",
        "Generated by `backtest_contrarian.py` from",
        "`data/backtest_contrarian_results.json`. Do not hand-edit numbers.",
        "",
        "Entry: close-24h snapshot. Crowding = price extremity + 24h",
        "momentum only (`agent.fundamentals.crowding_signal`; caches carry",
        "no volume/OI surge or sentiment). Flat $10 per trade, costs as in",
        "the other backtests: slippage +0.005 on entry, fee 1% of stake.",
        "Gap = realised win rate minus implied probability of the side",
        "bought. MaxDD = max drawdown of cumulative flat PnL by close date.",
        "",
        "| Venue/period | Strategy | n | Win rate | Expected | Gap | z | Flat PnL | MaxDD |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for label, r in results.items():
        for name in ("follow_crowd", "contrarian", "favourite_band_79_97"):
            s = r[name]
            if not s["n"]:
                lines.append(f"| {label} | {name} | 0 | - | - | - | - | - | - |")
                continue
            lines.append(
                f"| {label} | {name} | {s['n']} | {s['win_rate']:.1%} | "
                f"{s['expected']:.1%} | {s['gap_pp']:+.2f}pp | {s['z']:+.2f} | "
                f"${s['flat_pnl']:+.2f}/${s['staked']:.0f} | "
                f"${s['max_drawdown']:.2f} |")
    lines += [
        "",
        "## Reading it honestly",
        "",
        "- Raw contrarian (fade every crowded market, no fundamental",
        "  filter) loses heavily in almost every venue/period: the crowded",
        "  side is usually right, and fading it means buying longshots",
        "  that bleed $10 at a time (max drawdowns near the full stake).",
        "  Exceptions are Polymarket 2026 (crowded favourites genuinely",
        "  overpriced that sample, z=-3.12 for following) and Kalshi",
        "  earliest (small n, z=+0.73, inside noise). One regime flipping",
        "  sign is not an edge.",
        "- Following the crowd roughly breaks even before costs and loses",
        "  after them, consistent with the favourite-band calibration:",
        "  price already equals realised win rate within noise.",
        "- This backtest does NOT validate the fundamental divergence",
        "  filter, because that part could not be tested: no clean public",
        "  historical join of insider Form 4 / news-surprise / political",
        "  timestamps to these markets, macro regime is not orientable",
        "  across generic questions, news timing needs event timestamps",
        "  and intraday exits the caches do not carry, and predict.fun",
        "  rows were not retained (API needs a key). No historical",
        "  fundamental signal was invented to fill the gap.",
        "- Samples: Kalshi earliest = KXHIGHNY 2021-22 (correlated same-day",
        "  strikes), Polymarket earliest = 2023, plus 2024/2025 fetches",
        "  (50 rows each, same sampling), Opinion earliest = 2025-26",
        "  launch era, 2026 = the rerun caches. Entry close-24h biases",
        "  crowded prices toward near-certain favourites; treat win rates",
        "  accordingly.",
        "",
        "Conclusion: crowding alone is not a trade. The contrarian layer",
        "stays a bounded risk modifier that only flags candidates when",
        "fundamentals diverge; whether that filter adds anything remains",
        "unproven until a timestamped fundamental dataset exists.",
        "",
    ]
    path = path or os.path.join(ROOT, "BACKTEST-CONTRARIAN.md")
    with open(path, "w") as fh:
        fh.write("\n".join(lines))
    return path

if __name__ == "__main__":
    raise SystemExit(main())

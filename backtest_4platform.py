#!/usr/bin/env python3
"""Three-run agent-decision backtest across four platforms.

Longest real historical range available per platform from local caches
(no invented rows): Polymarket 2023-2026, Kalshi 2021-2022 + 2026,
Opinion 2025-2026, predict.fun 2026 (240 retained rows). Rows deduped
by market id per platform, sorted by close, one $10,000 paper bankroll
compounding across the full range. Aggressive profile default,
buy-the-rumour/sell-the-fact logic, NO drawdown stop and NO profit
target (user-set 26 Dec 2026, reverting the same-day -10% stop /
+5% target; that configuration is kept only as a comparison).
Entry close-24h, slippage +0.005, fee 1% of stake (same costs as
BACKTEST-PIPELINE.md). Stake is the agent's own decision (pipeline
Kelly + caps), never flat; flat $10 PnL is reference only.

Runs (explicit):
  run1_aggressive   shipped parameters: gate 1pp + thin-edge floor,
                    cap 3%, half-Kelly on 75%-shrunk edge. Historical
                    caches carry no confirmation signals, so every
                    trade is sized as if strong-confirmed: an upper
                    bound on aggression, stated not hidden.
  run2_moderate     gate 1pp, cap 2%, half-Kelly on half-shrunk edge.
  run3_conservative gate 1pp, cap 1%, quarter-Kelly on half-shrunk.

Fundamental/news/insider/political layers cannot be backtested here:
caches carry no such timestamps and none were invented. What is
judged is calibration + crowding + sizing over the longest range.
"""
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agent import strategy
from agent.models import Market
from backtest_contrarian import load_rows

ROOT = os.path.dirname(os.path.abspath(__file__))
BANKROLL = 10_000.0
# Previous configuration, comparison only (removed 26 Dec 2026):
PREV_DD_STOP = 0.10
PREV_TP_PCT = 0.05

RUNS = {
    # run: (min_edge, max_stake_pct, kelly_fraction, kelly_edge_shrink)
    "run1_aggressive": (0.01, 0.03, 0.5, 0.75),
    "run2_moderate": (0.01, 0.02, 0.5, 0.5),
    "run3_conservative": (0.01, 0.01, 0.25, 0.5),
}


def platform_rows():
    periods = load_rows()
    pf = os.path.join(ROOT, "data", "backtest_predict_fun_results.json")
    if os.path.exists(pf):
        periods["predict.fun/2026"] = json.load(open(pf))["rows"]
    by = defaultdict(dict)
    for label, rows in periods.items():
        venue = label.split("/")[0]
        for r in rows:
            by[venue][str(r["id"])] = r
    return {v: sorted(d.values(), key=lambda r: r["close"])
            for v, d in by.items()}


# Exit configs: current shipped logic has no drawdown stop and no
# profit target. The previous dd10_tp_bound is recomputed only as a
# comparison; its +5% cap is a settlement-cap bound (caches have no
# intra-trade path), not a claimed path fill.
EXIT_CONFIGS = {
    "no_dd_no_tp": (None, False),
    "prev_dd10_tp_bound": (PREV_DD_STOP, True),
}


def run(rows, cfg, dd_stop=None, tp_cap=False):
    min_edge, cap, kelly_frac, shrink = cfg
    saved = (strategy.KELLY_FRACTION, strategy.KELLY_EDGE_SHRINK)
    strategy.KELLY_FRACTION, strategy.KELLY_EDGE_SHRINK = kelly_frac, shrink
    try:
        equity = peak = BANKROLL
        max_dd = 0.0
        trades = wins = skips = halted = tp_capped = 0
        flat_pnl = 0.0
        codes = Counter()
        for r in rows:
            if dd_stop is not None and peak > 0 and (peak - equity) / peak >= dd_stop:
                halted += 1
                codes["DRAWDOWN_STOP"] += 1
                continue
            m = Market(r["venue"], str(r["id"]), r["question"],
                       r["entry_yes"], liquidity=r.get("volume") or 0.0,
                       spread=r.get("spread") if r.get("spread")
                       is not None else 0.01,
                       price_change_24h=r.get("chg24") or 0.0)
            d = strategy.decide(m, bankroll=equity, min_edge=min_edge,
                                max_stake_pct=cap)
            if d.action != "PAPER_BUY" or d.stake <= 0:
                skips += 1
                for c in d.reason_codes:
                    codes[c] += 1
                continue
            won = r["resolved_yes"] if d.side == "YES" \
                else not r["resolved_yes"]
            eff = min(0.99, d.implied + 0.005)
            pnl = (d.stake / eff - d.stake if won else -d.stake) \
                - 0.01 * d.stake
            if tp_cap and won and pnl > PREV_TP_PCT * d.stake:
                pnl = PREV_TP_PCT * d.stake
                tp_capped += 1
            flat_pnl += (10 / eff - 10 if won else -10) - 0.10
            equity += pnl
            trades += 1
            wins += int(won)
            peak = max(peak, equity)
            max_dd = max(max_dd, (peak - equity) / peak if peak else 0)
        return {"equity_end": round(equity, 2),
                "return_pct": round((equity / BANKROLL - 1) * 100, 3),
                "pnl": round(equity - BANKROLL, 2),
                "max_drawdown_pct": round(max_dd * 100, 3),
                "trades": trades, "wins": wins,
                "win_rate": round(wins / trades, 4) if trades else None,
                "skips": skips, "halted_by_drawdown_stop": halted,
                "tp_capped_trades": tp_capped,
                "flat10_pnl_reference": round(flat_pnl, 2),
                "top_skip_reasons": codes.most_common(5)}
    finally:
        strategy.KELLY_FRACTION, strategy.KELLY_EDGE_SHRINK = saved


def main():
    platforms = platform_rows()
    results = {}
    for venue, rows in sorted(platforms.items()):
        f = lambda t: datetime.fromtimestamp(
            t, timezone.utc).date().isoformat()
        results[venue] = {
            "rows": len(rows),
            "range": [f(rows[0]["close"]), f(rows[-1]["close"])],
            "runs": {name: {ec: run(rows, cfg, dd, tp)
                            for ec, (dd, tp) in EXIT_CONFIGS.items()}
                     for name, cfg in RUNS.items()},
        }
    out = {"generated": datetime.now(timezone.utc).isoformat(),
           "bankroll": BANKROLL, "drawdown_stop_pct": None,
           "profit_target_pct": None,
           "comparison_prev": {"drawdown_stop_pct": PREV_DD_STOP * 100,
                               "profit_target_pct": PREV_TP_PCT * 100},
           "exit_configs": list(EXIT_CONFIGS),
           "costs": {"slippage": 0.005, "fee_pct": 0.01},
           "runs": {k: {"min_edge": v[0], "max_stake_pct": v[1],
                        "kelly_fraction": v[2], "kelly_edge_shrink": v[3]}
                    for k, v in RUNS.items()},
           "platforms": results,
           "not_tested": ["fundamental/news/insider/political layers "
                          "(no historical timestamp join in caches)"]}
    with open(os.path.join(ROOT, "data",
                           "backtest_4platform_results.json"), "w") as fh:
        json.dump(out, fh, indent=2)
    lines = [
        "# Four-platform three-run backtest (26 Dec 2026)",
        "",
        "Generated by `backtest_4platform.py` from",
        "`data/backtest_4platform_results.json`. Do not hand-edit numbers.",
        "",
        "Longest real range per platform, rows deduped by market id,",
        "one $10,000 paper bankroll compounding across the full range,",
        "aggressive profile default, 88-98% band haircuts, "
        "buy-the-rumour/sell-the-fact "
        "logic, NO drawdown stop and NO profit target (user-set "
        "26 Dec 2026). Entry close-24h, slippage",
        "+0.005, fee 1%. Stake is the agent's own pipeline decision,",
        "never flat; flat $10 PnL is reference only. Run 1 aggressive",
        "(gate 1pp, cap 3%, half-Kelly on 75%-shrunk edge) sizes every",
        "historical trade as if strong-confirmed, since caches carry",
        "no confirmation signals: an upper bound, stated. Run 2",
        "moderate (cap 2%, half-Kelly, half-shrunk), run 3 conservative",
        "(cap 1%, quarter-Kelly, half-shrunk). Fundamental/news/insider",
        "layers are NOT in this backtest: no historical timestamp join",
        "exists in the caches and none was invented.",
        "",
        "Exit configs: no_dd_no_tp (current shipped logic: nothing",
        "halts on drawdown, no winner is capped; maxDD is observed",
        "only) vs prev_dd10_tp_bound (previous -10% stop plus +5%",
        "profit target as a settlement cap bound: caches have no",
        "intra-trade price path, so winning profit is capped at +5%",
        "of stake as a bound, not a claimed path fill). Without a",
        "drawdown stop a bad regime bleeds untruncated — that risk",
        "is the point of the comparison, stated not hidden.",
        "",
        "| Platform (range, rows) | Run | Exit config | Trades | Win rate | Return | PnL | MaxDD | TP-capped |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for venue, r in results.items():
        for name, by_exit in r["runs"].items():
            for ec, s in by_exit.items():
                wr = f"{s['win_rate']:.1%}" if s["win_rate"] is not None else "—"
                lines.append(
                    f"| {venue} ({r['range'][0]}..{r['range'][1]}, "
                    f"{r['rows']}) | {name} | {ec} | {s['trades']} | {wr} | "
                    f"{s['return_pct']:+.3f}% | ${s['pnl']:+,.2f} | "
                    f"{s['max_drawdown_pct']:.2f}% | {s['tp_capped_trades']} |")
    lines += ["", "## Top skip reasons per platform/run", ""]
    for venue, r in results.items():
        for name, by_exit in r["runs"].items():
            s = by_exit["no_dd_no_tp"]
            reasons = ", ".join(f"{c}×{n}"
                                for c, n in s["top_skip_reasons"]) or "—"
            lines.append(f"- {venue} {name} (no_dd_no_tp): skips "
                         f"{s['skips']}, halted "
                         f"{s['halted_by_drawdown_stop']}; {reasons}")
    lines += [
        "",
        "Reading honestly: this judges calibration/crowding/sizing over",
        "the longest cached range, not the fundamental layer. Small",
        "trade counts and one-period wins are not an edge claim.",
        "Forward-test on paper before believing any of it.",
        "",
    ]
    with open(os.path.join(ROOT, "BACKTEST-4PLATFORM.md"), "w") as fh:
        fh.write("\n".join(lines))
    for venue, r in results.items():
        print(f"\n{venue} {r['range']} rows={r['rows']}")
        for name, by_exit in r["runs"].items():
            for ec, s in by_exit.items():
                print(f"  {name} {ec}: trades={s['trades']} "
                      f"win={s['win_rate']} equity=${s['equity_end']} "
                      f"({s['return_pct']:+.3f}%) "
                      f"maxDD={s['max_drawdown_pct']:.2f}% "
                      f"tp_capped={s['tp_capped_trades']} "
                      f"skips={s['skips']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

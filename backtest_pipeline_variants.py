#!/usr/bin/env python3
"""Three-variant pipeline backtest on the cached resolved markets.

Same venues/periods/costs as BACKTEST-CONTRARIAN.md (Kalshi
earliest+2026, Polymarket earliest/2024/2025/2026, Opinion
earliest+2026; entry close-24h; flat $10; slippage +0.005, fee 1%).
predict.fun rows were not retained (API key), so its band numbers
stay as reported in BACKTEST-2026.md and are not rerun here.

Variants (explicit, apple-to-apple):
  baseline_old   pre-restructure heuristic: momentum x0.25 cap 3pp,
                 no venue haircut, Kelly on unshrunk edge, 3pp gate
  run1_restructured  parameters.py as shipped (active gate 1pp +
                 thin-edge longshot floor 0.15, venue haircuts)
  run2_conservative  5pp gate + skip extreme crowding (score >= 0.75)
  run3_no_calibration  active gate but venue haircut off
  gate_3pp / gate_2pp / gate_1p5pp / gate_1pp
                 gate grid, moderate sizing (cap 2%, half-Kelly on
                 half-shrunk edge); thin-edge floor applies to all
  sizing_conservative / sizing_moderate / sizing_aggressive
                 at the 1pp gate: cap 1% quarter-Kelly / cap 2%
                 half-Kelly / cap 3% half-Kelly on 75%-shrunk edge
                 (aggressive sizing proxy: historical caches have no
                 confirmation signals, so this sizes every trade as
                 if confirmed — an upper bound on aggression)

Historical caches carry no insider/news/political timestamps, so
the fundamental/news layers cannot be backtested here and are not
invented. What varies is exactly what the caches can judge.
"""
import json
import math
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agent import strategy
from agent.fundamentals import crowding_signal
from agent.models import Market
from backtest_contrarian import load_rows, summarise

ROOT = os.path.dirname(os.path.abspath(__file__))


VARIANT_CONFIG = {
    # variant: (min_edge, skip_extreme, max_stake_pct, kelly_fraction,
    #           kelly_edge_shrink)
    "baseline_old": (0.03, False, 0.02, 0.5, 1.0),
    "run1_restructured": (0.01, False, 0.02, 0.5, 0.5),
    "run2_conservative": (0.05, True, 0.01, 0.5, 0.5),
    "run3_no_calibration": (0.01, False, 0.02, 0.5, 0.5),
    "gate_3pp": (0.03, False, 0.02, 0.5, 0.5),
    "gate_2pp": (0.02, False, 0.02, 0.5, 0.5),
    "gate_1p5pp": (0.015, False, 0.02, 0.5, 0.5),
    "gate_1pp": (0.01, False, 0.02, 0.5, 0.5),
    "sizing_conservative": (0.01, False, 0.01, 0.25, 0.5),
    "sizing_moderate": (0.01, False, 0.02, 0.5, 0.5),
    "sizing_aggressive": (0.01, False, 0.03, 0.5, 0.75),
}


def _apply_variant(variant):
    min_edge, skip_extreme, max_stake_pct, kelly_fraction, shrink = \
        VARIANT_CONFIG[variant]
    if variant == "baseline_old":
        strategy.MOMENTUM_WEIGHT = 0.25
        strategy.MOMENTUM_CAP = 0.03
        strategy.LONGSHOT_SHRINK = 0.04
        strategy.venue_haircut = lambda venue, price: 0.0
    elif variant == "run3_no_calibration":
        strategy.venue_haircut = lambda venue, price: 0.0
    strategy.KELLY_FRACTION = kelly_fraction
    strategy.KELLY_EDGE_SHRINK = shrink
    return min_edge, skip_extreme, max_stake_pct


def _save_strategy():
    return (strategy.MOMENTUM_WEIGHT, strategy.MOMENTUM_CAP,
            strategy.KELLY_EDGE_SHRINK, strategy.KELLY_FRACTION,
            strategy.venue_haircut, strategy.LONGSHOT_SHRINK)


def _restore_strategy(saved):
    (strategy.MOMENTUM_WEIGHT, strategy.MOMENTUM_CAP,
     strategy.KELLY_EDGE_SHRINK, strategy.KELLY_FRACTION,
     strategy.venue_haircut, strategy.LONGSHOT_SHRINK) = saved


def run_variant(rows, variant):
    saved = _save_strategy()
    try:
        min_edge, skip_extreme, max_stake_pct = _apply_variant(variant)
        trades = []
        for r in rows:
            if skip_extreme:
                crowd = crowding_signal(r["entry_yes"],
                                        r.get("chg24") or 0.0)
                if crowd.side and crowd.score >= 0.75:
                    continue
            m = Market(r["venue"], str(r["id"]), r["question"],
                       r["entry_yes"], liquidity=r.get("volume") or 0.0,
                       spread=r.get("spread") if r.get("spread")
                       is not None else 0.01,
                       price_change_24h=r.get("chg24") or 0.0)
            d = strategy.decide(m, bankroll=1000.0, min_edge=min_edge,
                                max_stake_pct=max_stake_pct)
            if d.action != "PAPER_BUY":
                continue
            won = r["resolved_yes"] if d.side == "YES" \
                else not r["resolved_yes"]
            trades.append((r["close"], d.implied, won))
        return summarise(trades)
    finally:
        _restore_strategy(saved)


VARIANTS = tuple(VARIANT_CONFIG)


AGENT_BANKROLL = 10_000.0
from agent.parameters import DRAWDOWN_STOP_PCT  # -10% from peak (user-set)


def run_agent_variant(rows, variant):
    """Agent-decision mode: stake comes from the pipeline itself
    (model probability -> half-Kelly on half-shrunk edge -> per-market
    cap -> size multipliers), bankroll compounds trade by trade in
    close order, drawdown stop halts new entries. Fundamental/news
    modifiers are absent historically (no timestamp join), so their
    multiplier is 1.0 here and that limit is stated, not filled in.
    Costs identical to flat mode: slippage +0.005, fee 1% of stake.
    """
    saved = _save_strategy()
    try:
        min_edge, skip_extreme, max_stake_pct = _apply_variant(variant)
        equity = peak = AGENT_BANKROLL
        max_dd = 0.0
        trades = wins = skips = halted = 0
        codes = {}
        for r in sorted(rows, key=lambda x: x["close"]):
            if peak > 0 and (peak - equity) / peak >= DRAWDOWN_STOP_PCT:
                halted += 1
                codes["DRAWDOWN_STOP"] = codes.get("DRAWDOWN_STOP", 0) + 1
                continue
            if skip_extreme:
                crowd = crowding_signal(r["entry_yes"],
                                        r.get("chg24") or 0.0)
                if crowd.side and crowd.score >= 0.75:
                    skips += 1
                    codes["EXTREME_CROWDING_SKIP"] = \
                        codes.get("EXTREME_CROWDING_SKIP", 0) + 1
                    continue
            m = Market(r["venue"], str(r["id"]), r["question"],
                       r["entry_yes"], liquidity=r.get("volume") or 0.0,
                       spread=r.get("spread") if r.get("spread")
                       is not None else 0.01,
                       price_change_24h=r.get("chg24") or 0.0)
            d = strategy.decide(m, bankroll=equity, min_edge=min_edge,
                                max_stake_pct=max_stake_pct)
            for code in d.reason_codes:
                codes[code] = codes.get(code, 0) + 1
            if d.action != "PAPER_BUY" or d.stake <= 0:
                skips += 1
                continue
            won = r["resolved_yes"] if d.side == "YES" \
                else not r["resolved_yes"]
            eff = min(0.99, d.implied + 0.005)
            pnl = (d.stake / eff - d.stake if won else -d.stake) \
                - 0.01 * d.stake
            equity += pnl
            trades += 1
            wins += int(won)
            peak = max(peak, equity)
            max_dd = max(max_dd, (peak - equity) / peak if peak else 0)
        return {"bankroll_start": AGENT_BANKROLL,
                "equity_end": round(equity, 2),
                "return_pct": round((equity / AGENT_BANKROLL - 1) * 100, 3),
                "max_drawdown_pct": round(max_dd * 100, 3),
                "trades": trades, "wins": wins,
                "win_rate": round(wins / trades, 4) if trades else None,
                "skips": skips, "halted_by_drawdown_stop": halted,
                "reason_codes": codes}
    finally:
        _restore_strategy(saved)


def main():
    periods = load_rows()
    results = {}
    for label, rows in sorted(periods.items()):
        results[label] = {"rows": len(rows)}
        for variant in VARIANTS:
            results[label][variant] = run_variant(rows, variant)
            results[label][variant + "_agent"] = \
                run_agent_variant(rows, variant)
    totals = {}
    for variant in VARIANTS:
        n = sum(results[l][variant]["n"] for l in results)
        pnl = sum(results[l][variant].get("flat_pnl", 0) for l in results)
        wins = sum(results[l][variant]["n"]
                   * (results[l][variant].get("win_rate") or 0)
                   for l in results)
        totals[variant] = {"n": n, "flat_pnl": round(pnl, 2),
                           "win_rate": round(wins / n, 4) if n else None}
    out = {"generated": datetime.now(timezone.utc).isoformat(),
           "costs": {"slippage": 0.005, "fee_pct": 0.01, "stake": 10},
           "variants": list(VARIANTS), "periods": results,
           "totals": totals,
           "not_tested": ["fundamental/news layers (no historical "
                          "timestamp join in caches)",
                          "predict.fun (rows not retained)"]}
    with open(os.path.join(ROOT, "data",
                           "backtest_pipeline_variants.json"), "w") as fh:
        json.dump(out, fh, indent=2)
    write_markdown(results, totals)
    for label, r in results.items():
        print(f"\n{label}: {r['rows']} rows")
        for variant in VARIANTS:
            s = r[variant]
            if s["n"]:
                print(f"  {variant:20s} n={s['n']:4d} "
                      f"win={s['win_rate']:.1%} exp={s['expected']:.1%} "
                      f"gap={s['gap_pp']:+.2f}pp z={s['z']:+.2f} "
                      f"pnl=${s['flat_pnl']:+.2f}/${s['staked']:.0f} "
                      f"maxDD=${s['max_drawdown']:.2f}")
            else:
                print(f"  {variant:20s} n=0")
    print("\nTOTALS flat", json.dumps(totals))
    for label, r in results.items():
        for variant in VARIANTS:
            a = r[variant + "_agent"]
            print(f"AGENT {label} {variant}: equity ${a['equity_end']} "
                  f"({a['return_pct']:+.3f}%) maxDD "
                  f"{a['max_drawdown_pct']:.2f}% trades {a['trades']} "
                  f"win {a['win_rate']} skips {a['skips']} "
                  f"halted {a['halted_by_drawdown_stop']}")
    return 0


def write_markdown(results, totals):
    lines = [
        "# Pipeline variant backtest (26 Dec 2026 restructure)",
        "",
        "Generated by `backtest_pipeline_variants.py` from",
        "`data/backtest_pipeline_variants.json`. Do not hand-edit numbers.",
        "",
        "Same cached venue/periods and costs as BACKTEST-CONTRARIAN.md:",
        "entry close-24h, flat $10 per agent PAPER_BUY, slippage +0.005,",
        "fee 1%. Variants: `baseline_old` (pre-restructure, 3pp gate),",
        "`run1_restructured` (shipped active gate 1pp + thin-edge",
        "longshot floor 0.15), `run2_conservative` (5pp + skip extreme",
        "crowding), `run3_no_calibration` (venue haircut off),",
        "`gate_*` grid at moderate sizing, `sizing_*` at the 1pp gate",
        "(conservative cap1% quarter-Kelly / moderate cap2% half-Kelly",
        "/ aggressive cap3% half-Kelly on 75%-shrunk edge; aggressive",
        "sizes every historical trade as if confirmed, an upper bound",
        "since caches carry no confirmation signals).",
        "Fundamental/news layers are NOT in this backtest: caches carry",
        "no insider/news timestamps and none were invented. predict.fun",
        "rows were not retained; its band numbers stay in BACKTEST-2026.md.",
        "",
        "| Venue/period | Variant | n | Win rate | Expected | Gap | z | Flat PnL | MaxDD |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for label, r in results.items():
        for variant in VARIANTS:
            s = r[variant]
            if s["n"]:
                lines.append(
                    f"| {label} | {variant} | {s['n']} | "
                    f"{s['win_rate']:.1%} | {s['expected']:.1%} | "
                    f"{s['gap_pp']:+.2f}pp | {s['z']:+.2f} | "
                    f"${s['flat_pnl']:+.2f}/${s['staked']:.0f} | "
                    f"${s['max_drawdown']:.2f} |")
            else:
                lines.append(f"| {label} | {variant} | 0 | — | — | — | "
                             f"— | $0.00 | $0.00 |")
    lines += ["", "## Totals across all periods", "",
              "| Variant | n | Win rate | Flat PnL |",
              "|---|---:|---:|---:|"]
    for variant in VARIANTS:
        t = totals[variant]
        wr = f"{t['win_rate']:.1%}" if t["win_rate"] is not None else "—"
        lines.append(f"| {variant} | {t['n']} | {wr} | "
                     f"${t['flat_pnl']:+.2f} |")
    lines += ["", "## Agent-decision mode (primary)", "",
              "Bankroll $10,000 paper, compounding, stake from the",
              "pipeline itself (half-Kelly on half-shrunk edge, caps,",
              "size multipliers), drawdown stop at -10% from peak (user-set).",
              "Fundamental/news modifiers absent historically (no",
              "timestamp join), multiplier 1.0, stated not invented.",
              "Flat $10 above is reference only.", "",
              "| Venue/period | Variant | Equity end | Return | MaxDD | Trades | Win rate | Skips |",
              "|---|---|---:|---:|---:|---:|---:|---:|"]
    for label, r in results.items():
        for variant in VARIANTS:
            a = r[variant + "_agent"]
            wr = f"{a['win_rate']:.1%}" if a["win_rate"] is not None else "—"
            lines.append(
                f"| {label} | {variant} | ${a['equity_end']:,.2f} | "
                f"{a['return_pct']:+.3f}% | {a['max_drawdown_pct']:.2f}% | "
                f"{a['trades']} | {wr} | {a['skips']} |")
    lines += [
        "",
        "Reading honestly: the old 3pp gate made 3 trades from 1,034",
        "markets. Loosening without the thin-edge floor buys deep",
        "longshots (win ~11%, worst period at the -10% drawdown stop).",
        "The shipped 1pp gate + 0.15 floor trades tens of times with",
        "controlled drawdown and near-breakeven aggregate after costs;",
        "that is an activity/risk trade-off for forward-testing, not",
        "an edge claim. Aggressive sizing scales both wins and bleed.",
        "Forward-test on paper before believing any of it.",
        "",
    ]
    with open(os.path.join(ROOT, "BACKTEST-PIPELINE.md"), "w") as fh:
        fh.write("\n".join(lines))


if __name__ == "__main__":
    raise SystemExit(main())

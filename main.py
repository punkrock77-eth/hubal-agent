#!/usr/bin/env python3
"""Hubal Agent CLI.

Modes (explicit, user-chosen):
  --mode scan        default; read-only live prediction scanning, signals only
  --mode paper       signals recorded to a local paper ledger, no orders
  --mode auto-trade  opt-in only; requires --i-understand-live-risk, your own
                     venue keys in environment variables, risk limits and a
                     kill switch. No order implementation ships in this repo
                     (see agent/execution.py) -- it refuses rather than trade
                     with an unproven heuristic.

Examples:
  python3 main.py                                  # scan sample markets
  python3 main.py --live                           # scan live public markets
  python3 main.py --live --mode paper              # + paper ledger
  python3 main.py --live --prob-band 0.79 0.97     # favourite band only
  python3 main.py --backtest                       # sample backtest
  python3 main.py --backtest-live                  # public historical data
"""
import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from agent import venues
from agent.backtest import run_backtest
from agent.config import Config, MODES, load_config_file
from agent.execution import LiveTradingDisabled, adapter_for
from agent.ledger import append_decisions, daily_loss_state
from agent import fundamentals as fund
from agent.models import Market
from agent.strategy import (decide, apply_basket_cap, apply_correlation_cap,
                            apply_daily_loss_cap)

ROOT = pathlib.Path(__file__).parent
RISK_WARNING = (
    "WARNING: this agent's fair-probability heuristic is NOT a proven edge. "
    "Prediction markets are usually well calibrated. You can lose money. "
    "Default mode is read-only scanning; auto-trade is opt-in, needs your "
    "own keys, and ships without an order implementation."
)


def load_sample(name):
    data = json.loads((ROOT / "data" / name).read_text())
    markets = []
    for row in data:
        try:
            markets.append(Market(**row))
        except (ValueError, TypeError) as e:
            print(f"skipping malformed sample row: {e}", file=sys.stderr)
    return markets


def scan(markets, cfg, modifier=None, orientation=0, crowd=None,
         phase="none", surprise_sign=0):
    r = cfg.risk
    decisions = [decide(m, bankroll=r.bankroll, min_edge=r.min_edge,
                        max_stake_pct=r.max_stake_pct, min_liquidity=r.min_liquidity,
                        max_spread=r.max_spread, min_probability=r.min_probability,
                        max_probability=r.max_probability,
                        fundamentals=modifier, orientation=orientation,
                        crowd=crowd, phase=phase,
                        surprise_sign=surprise_sign)
                 for m in markets]
    decisions.sort(key=lambda d: d.edge, reverse=True)
    # Basket cap over all decisions (ledger included), strongest edge first; demoted
    # decisions are SKIP/stake 0 before print, execution and ledger.
    apply_correlation_cap(decisions, r.bankroll, r.max_group_exposure_pct)
    apply_basket_cap(decisions, r.bankroll, r.max_total_exposure_pct)
    realized_today, committed_today = daily_loss_state(cfg.ledger)
    apply_daily_loss_cap(decisions, r.bankroll, r.max_daily_loss_pct,
                         realized_pnl_today=realized_today,
                         committed_stake_today=committed_today)
    adapter = adapter_for(cfg)
    for d in decisions[:cfg.top]:
        print(f"[{d.venue}] {d.action:9s} {d.side:3s} implied={d.implied:.3f} "
              f"fair={d.fair:.3f} edge={d.edge:+.3f} stake={d.stake:.2f} | {d.question[:90]}")
        print("   " + " | ".join(d.reasons))
        if d.action == "PAPER_BUY":
            result = adapter.execute(d)  # dry-run unless auto-trade adapter implemented
            print(f"   execution: {result['status']} (order_placed={result['order_placed']})")
    if cfg.mode == "paper":
        n = append_decisions(cfg.ledger, decisions)
        print(f"\nLogged {n} paper decisions to {cfg.ledger} (paper only, no orders placed)")
    elif cfg.mode == "scan":
        print(f"\nScan mode: {len(decisions)} signals, nothing recorded, no orders.")
    return decisions


def build_config(args):
    cfg = load_config_file(args.config) if args.config else Config()
    if args.mode:
        cfg.mode = args.mode
    if args.bankroll is not None:
        cfg.risk.bankroll = args.bankroll
    if args.min_edge is not None:
        cfg.risk.min_edge = args.min_edge
    if args.prob_band:
        cfg.risk.min_probability, cfg.risk.max_probability = args.prob_band
    if args.top is not None:
        cfg.top = args.top
    if args.ledger:
        cfg.ledger = args.ledger
    cfg.live_risk_acknowledged = bool(args.i_understand_live_risk)
    return cfg.validate()


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Hubal Agent: scan (default) / paper / auto-trade (opt-in)",
        epilog=RISK_WARNING)
    ap.add_argument("--mode", choices=MODES, default=None,
                    help="scan = read-only signals (default); paper = signals + paper "
                         "ledger; auto-trade = opt-in live execution interface")
    ap.add_argument("--live", action="store_true",
                    help="read live public Polymarket+Kalshi markets (read-only)")
    ap.add_argument("--backtest", action="store_true",
                    help="backtest sample resolved markets per venue")
    ap.add_argument("--backtest-live", action="store_true",
                    help="backtest public resolved/historical data per venue (read-only)")
    ap.add_argument("--config", help="JSON config file (non-secret settings only)")
    ap.add_argument("--bankroll", type=float, default=None)
    ap.add_argument("--min-edge", type=float, default=None)
    ap.add_argument("--prob-band", type=float, nargs=2, metavar=("MIN", "MAX"),
                    help="only consider implied probabilities in [MIN, MAX], e.g. 0.79 0.97")
    ap.add_argument("--top", type=int, default=None)
    ap.add_argument("--ledger", default=None)
    ap.add_argument("--fundamentals", metavar="FILE",
                    help="JSON fundamental inputs (insider_trades, news_events, "
                         "macro, political_events); see docs/FUNDAMENTALS.md")
    ap.add_argument("--fundamentals-live-macro", action="store_true",
                    help="fetch macro regime live from keyless FRED CSV")
    ap.add_argument("--orientation", type=int, choices=(-1, 0, 1), default=0,
                    help="fundamental score orientation: +1 YES=risk-on, "
                         "-1 YES=risk-off, 0 unknown (default; blackout/size "
                         "cuts only, no probability shift)")
    ap.add_argument("--i-understand-live-risk", action="store_true",
                    help="required acknowledgement for --mode auto-trade")
    args = ap.parse_args(argv)

    try:
        cfg = build_config(args)
    except (ValueError, OSError, json.JSONDecodeError) as e:
        ap.error(str(e))

    if cfg.mode == "auto-trade":
        print(RISK_WARNING, file=sys.stderr)
        try:
            adapter_for(cfg).preflight()
        except LiveTradingDisabled as e:
            print(f"auto-trade refused: {e}", file=sys.stderr)
            return 2

    if args.backtest:
        for name in ("sample_polymarket_resolved.json", "sample_kalshi_resolved.json",
                     "sample_predict_resolved.json"):
            ms = load_sample(name)
            print(json.dumps(run_backtest(ms, bankroll=cfg.risk.bankroll,
                                          min_edge=cfg.risk.min_edge), indent=2))
        print("NOTE: sample backtest data is synthetic/illustrative, labelled in data files.")
        print("predict.fun sample here is synthetic; real 2026 mainnet backtest: backtest_predict_fun.py (free API key).")
        return 0

    if args.backtest_live:
        for name, fn in (("polymarket", venues.polymarket_resolved),
                         ("kalshi", venues.kalshi_historical)):
            try:
                ms = fn(limit=200)
                print(name, json.dumps(run_backtest(ms, bankroll=cfg.risk.bankroll,
                                                    min_edge=cfg.risk.min_edge), indent=2))
            except Exception as e:
                print(name, "FAILED", e)
        print("predict.fun: mainnet API key required; testnet reachability only:")
        st = venues.predict_status()
        print(json.dumps(st, indent=2))
        print("CAVEATS: Polymarket Gamma closed markets show settled 1/0 only -> entry unavailable -> unusable, not invented.")
        print("Kalshi entry proxy = last_price_dollars (near-close last trade): calibration/PnL are optimistic, not a realistic entry.")
        return 0

    if args.live:
        markets = []
        for fn in (venues.polymarket_live, venues.kalshi_live):
            try:
                got = fn()
                print(f"{fn.__name__}: {len(got)} markets")
                markets += got
            except Exception as e:
                print(f"{fn.__name__}: FAILED ({e})")
        if not markets:
            print("No live markets fetched; falling back to sample.")
            markets = load_sample("sample_live.json")
    else:
        markets = load_sample("sample_live.json")
        print(f"Sample mode: {len(markets)} markets (use --live for public APIs)")

    print(f"Mode: {cfg.mode} | bankroll={cfg.risk.bankroll} min_edge={cfg.risk.min_edge} "
          f"prob_band=[{cfg.risk.min_probability}, {cfg.risk.max_probability}] "
          f"max_stake={cfg.risk.max_stake_pct:.0%} exposure_cap={cfg.risk.max_total_exposure_pct:.0%}")
    modifier = None
    crowd, phase, surprise_sign = None, "none", 0
    try:
        inputs = {}
        if args.fundamentals:
            inputs = json.loads(pathlib.Path(args.fundamentals).read_text())
        if args.fundamentals_live_macro:
            snapshot = fund.fetch_fred()
            inputs.setdefault("macro", {}).update(
                {k: list(v) for k, v in snapshot.items()})
            print(f"macro live from FRED: {sorted(snapshot)}")
        if inputs:
            modifier, crowd, phase, surprise_sign = \
                fund.inputs_to_context(inputs)
            print("fundamentals: " + " | ".join(modifier.reasons))
            print(f"news phase: {phase} (surprise sign {surprise_sign:+d})")
    except Exception as e:
        print(f"fundamentals FAILED ({e}); scanning without modifier",
              file=sys.stderr)
        modifier = None
    crowd, phase, surprise_sign = None, "none", 0
    try:
        scan(markets, cfg, modifier=modifier, orientation=args.orientation,
             crowd=crowd, phase=phase, surprise_sign=surprise_sign)
    except LiveTradingDisabled as e:
        print(f"auto-trade refused: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

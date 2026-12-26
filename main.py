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
from agent.autotrade import AutoTradeRefused
from agent.execution import LiveTradingDisabled, adapter_for
from agent.ledger import append_decisions
from agent import fundamentals as fund
from agent.models import Market
from agent.notify import events_from_decisions, print_alerts, send_webhook
from agent.pipeline import run_pipeline

ROOT = pathlib.Path(__file__).parent
RISK_WARNING = (
    "WARNING: this agent's fair-probability heuristic is NOT a proven edge. "
    "Prediction markets are usually well calibrated. You can lose money. "
    "Default mode is read-only scanning; auto-trade is opt-in, needs your "
    "own keys, and ships without an order implementation."
)


def load_sample(name):
    data = json.loads((ROOT / "agent" / "data" / name).read_text())
    markets = []
    for row in data:
        try:
            markets.append(Market(**row))
        except (ValueError, TypeError) as e:
            print(f"skipping malformed sample row: {e}", file=sys.stderr)
    return markets


def scan(markets, cfg, modifier=None, orientation=0, crowd=None,
         phase="none", surprise_sign=0, news_context=None):
    # One pipeline for CLI and MCP: per-market stages in
    # strategy.decide, scan-level caps in agent/pipeline.py.
    decisions = run_pipeline(markets, cfg.risk, modifier=modifier,
                             orientation=orientation, crowd=crowd,
                             phase=phase, surprise_sign=surprise_sign,
                             news_context=news_context,
                             ledger_path=cfg.ledger)
    adapter = adapter_for(cfg)
    # Execute every PAPER_BUY through the adapter gates, not just the
    # printed top-N: in auto-trade mode a buy beyond --top must still
    # hit the limits, kill switch and order log.
    results = {}
    for d in decisions:
        if d.action == "PAPER_BUY":
            results[id(d)] = adapter.execute(d)
    for d in decisions[:cfg.top]:
        print(f"[{d.venue}] {d.action:9s} {d.side:3s} implied={d.implied:.3f} "
              f"fair={d.fair:.3f} edge={d.edge:+.3f} stake={d.stake:.2f} | {d.question[:90]}")
        print("   " + " | ".join(d.reasons))
        if id(d) in results:
            result = results[id(d)]
            print(f"   execution: {result['status']} (order_placed={result['order_placed']})")
    if cfg.mode == "auto-trade":
        kind = "dry-run (mock transport, nothing sent)" \
            if cfg.auto_trade_dry_run else "live-requested"
        print(f"\nAuto-trade {kind}: {len(results)} order(s) processed, "
              f"logged to {cfg.order_log}")
    events = events_from_decisions(decisions)
    print_alerts(events)
    if getattr(cfg, "webhook_url", None) and events:
        try:
            ok = send_webhook(cfg.webhook_url, events)
            print(f"webhook: {'sent' if ok else 'non-2xx'} "
                  f"({len(events)} event(s))")
        except Exception as e:
            print(f"webhook FAILED ({e}); decisions unaffected",
                  file=sys.stderr)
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
    cfg.webhook_url = args.webhook_url
    cfg.auto_trade_confirmed = bool(args.confirm_auto_trade)
    cfg.auto_trade_dry_run = not bool(args.auto_trade_live)
    if args.order_log:
        cfg.order_log = args.order_log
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
    ap.add_argument("--investing-news", action="store_true",
                    help="fetch Investing.com economy RSS headlines live "
                         "(public, no login) as macro regime context")
    ap.add_argument("--investing-calendar", metavar="FILE",
                    help="Investing economic-calendar input file "
                         "(.json/.csv rows or saved .html page); the live "
                         "calendar page blocks this machine (403), so "
                         "calendar data enters as pasted/exported input")
    ap.add_argument("--forexfactory-calendar", metavar="live|FILE",
                    nargs="?", const="live", default=None,
                    help="ForexFactory economic calendar: 'live' "
                         "(default when flag present) fetches the "
                         "public nfs.faireconomy.media thisweek JSON "
                         "feed, cached 6h; or a saved feed JSON file")
    ap.add_argument("--x-noise", metavar="FILE",
                    help="X FOMO/noise snapshot JSON (mentions, sentiment, "
                         "influencer posts); structured input only, "
                         "never scraped, no account used")
    ap.add_argument("--orientation", type=int, choices=(-1, 0, 1), default=0,
                    help="fundamental score orientation: +1 YES=risk-on, "
                         "-1 YES=risk-off, 0 unknown (default; blackout/size "
                         "cuts only, no probability shift)")
    ap.add_argument("--i-understand-live-risk", action="store_true",
                    help="required acknowledgement for --mode auto-trade")
    ap.add_argument("--confirm-auto-trade", action="store_true",
                    help="typed confirmation for auto-trade (or env "
                         "HUBAL_AUTO_TRADE_CONFIRM=1); without it "
                         "auto-trade refuses")
    ap.add_argument("--auto-trade-live", action="store_true",
                    help="request live execution instead of dry-run; "
                         "the shipped code has no venue order "
                         "transport and will refuse (see INSTALL.md)")
    ap.add_argument("--webhook-url", default=None,
                    help="optional HTTPS webhook for candidate/blackout "
                         "alert JSON (signal fields only, no keys)")
    ap.add_argument("--order-log", default=None,
                    help="auto-trade order log path "
                         "(default logs/order_log.jsonl)")
    args = ap.parse_args(argv)

    try:
        cfg = build_config(args)
    except (ValueError, OSError, json.JSONDecodeError) as e:
        ap.error(str(e))

    if cfg.mode == "auto-trade":
        print(RISK_WARNING, file=sys.stderr)
        try:
            adapter_for(cfg).preflight()
        except (LiveTradingDisabled, AutoTradeRefused) as e:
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
    news_context = None
    try:
        inputs = {}
        if args.fundamentals:
            inputs = json.loads(pathlib.Path(args.fundamentals).read_text())
        if args.investing_news:
            from agent.investing import fetch_investing_rss
            headlines = fetch_investing_rss("economy")
            inputs["investing_headlines"] = [
                {"title": h.title, "published_at": h.published_at,
                 "link": h.link} for h in headlines]
            print(f"investing headlines live: {len(headlines)}")
        if args.investing_calendar:
            from agent.investing import load_calendar_file
            cal = load_calendar_file(args.investing_calendar)
            inputs.setdefault("investing_calendar", []).extend(
                {"event": e.kind, "release_at": e.release_at,
                 "impact": e.impact, "actual": e.actual,
                 "forecast": e.consensus} for e in cal)
            print(f"investing calendar input: {len(cal)} events")
        if args.forexfactory_calendar:
            from agent.forexfactory import fetch_ff_calendar, load_ff_file
            if args.forexfactory_calendar == "live":
                cal, src = fetch_ff_calendar()
            else:
                cal, src = load_ff_file(args.forexfactory_calendar), "file"
            inputs.setdefault("forexfactory_calendar", []).extend(
                {"title": e.kind, "date": e.release_at,
                 "impact": e.impact, "actual": e.actual,
                 "forecast": e.consensus} for e in cal)
            print(f"forexfactory calendar {src}: {len(cal)} events")
        if args.x_noise:
            inputs["x_noise"] = json.loads(
                pathlib.Path(args.x_noise).read_text())
            print("x noise snapshot loaded (structured input)")
        if args.fundamentals_live_macro:
            snapshot = fund.fetch_fred()
            inputs.setdefault("macro", {}).update(
                {k: list(v) for k, v in snapshot.items()})
            print(f"macro live from FRED: {sorted(snapshot)}")
        if inputs:
            # News state machine is authoritative for news: strip
            # news_events from the modifier so its shift is counted
            # once (in decide_news), not twice.
            modifier_inputs = {k: v for k, v in inputs.items()
                               if k != "news_events"}
            modifier, crowd, phase, surprise_sign = \
                fund.inputs_to_context(modifier_inputs)
            news_context = fund.news_context_from_inputs(inputs)
            print("fundamentals: " + " | ".join(modifier.reasons))
            print(f"news events: {len(news_context['events'])} "
                  f"(state machine per market)")
    except Exception as e:
        print(f"fundamentals FAILED ({e}); scanning without modifier",
              file=sys.stderr)
        modifier = None
        news_context = None
    try:
        scan(markets, cfg, modifier=modifier, orientation=args.orientation,
             crowd=crowd, phase=phase, surprise_sign=surprise_sign,
             news_context=news_context)
    except (LiveTradingDisabled, AutoTradeRefused) as e:
        print(f"auto-trade refused: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

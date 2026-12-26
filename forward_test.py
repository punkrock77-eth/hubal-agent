#!/usr/bin/env python3
"""Forward-test paper scanner: record decisions, place no orders.

Runs the shipped pipeline (active gate, confirmed thin-edge entries,
aggressive sizing only for strong confirmed candidates) over live
public markets or the bundled sample, and appends one structured
JSONL row per scan to the log: timestamp, per-decision side/edge/
stake/action/reason codes, and the news-decision log dict when
present. That log is what a later audit scores for realised win
rate; nothing here needs a key and nothing trades.

Examples:
  python3 forward_test.py                 # sample markets, one scan
  python3 forward_test.py --live          # live public markets
  python3 forward_test.py --live --interval-minutes 15 --scans 96
  python3 forward_test.py --live --fundamentals inputs.json --orientation 1

Scheduling is deliberately left to the operator (cron/systemd);
this script only scans when run, or loops when asked.
"""
import argparse
import json
import pathlib
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from agent import fundamentals as fund
from agent import venues
from agent.config import Config
from agent.models import Market
from agent.pipeline import run_pipeline

ROOT = pathlib.Path(__file__).parent


def load_sample():
    data = json.loads((ROOT / "agent" / "data" / "sample_live.json").read_text())
    markets = []
    for row in data:
        try:
            markets.append(Market(**row))
        except (ValueError, TypeError):
            continue
    return markets


def fetch_live():
    markets = []
    for fn in (venues.polymarket_live, venues.kalshi_live):
        try:
            markets += fn()
        except Exception as e:
            print(f"{fn.__name__}: FAILED ({e})", file=sys.stderr)
    return markets


def scan_once(markets, cfg, modifier=None, orientation=0,
              news_context=None):
    decisions = run_pipeline(markets, cfg.risk, modifier=modifier,
                             orientation=orientation,
                             news_context=news_context)
    return {
        "ts": datetime.now(timezone.utc).isoformat(),
        "mode": "forward-test-paper",
        "orders_placed": False,
        "bankroll": cfg.risk.bankroll,
        "min_edge": cfg.risk.min_edge,
        "active_mode": cfg.risk.active_mode,
        "markets": len(markets),
        "paper_buys": sum(1 for d in decisions
                          if d.action == "PAPER_BUY"),
        "decisions": [{
            "venue": d.venue, "market_id": d.market_id,
            "question": d.question, "side": d.side,
            "implied": d.implied, "fair": d.fair, "edge": d.edge,
            "stake": d.stake, "action": d.action,
            "reason_codes": d.reason_codes,
            "news_decision": d.news_decision,
        } for d in decisions],
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--live", action="store_true",
                    help="live public Polymarket+Kalshi (read-only)")
    ap.add_argument("--log", default="logs/forward_test.jsonl")
    ap.add_argument("--bankroll", type=float, default=10000.0)
    ap.add_argument("--fundamentals", metavar="FILE",
                    help="JSON fundamental inputs, as main.py")
    ap.add_argument("--orientation", type=int, choices=(-1, 0, 1),
                    default=0)
    ap.add_argument("--interval-minutes", type=float, default=0,
                    help="repeat scans at this interval (0 = once)")
    ap.add_argument("--scans", type=int, default=1,
                    help="number of scans when interval is set")
    args = ap.parse_args(argv)

    cfg = Config(mode="paper")
    cfg.risk.bankroll = args.bankroll
    cfg.validate()
    modifier, news_context = None, None
    if args.fundamentals:
        inputs = json.loads(pathlib.Path(args.fundamentals).read_text())
        modifier_inputs = {k: v for k, v in inputs.items()
                           if k != "news_events"}
        modifier, _crowd, _phase, _sign = \
            fund.inputs_to_context(modifier_inputs)
        news_context = fund.news_context_from_inputs(inputs)

    log_path = pathlib.Path(args.log)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    scans = args.scans if args.interval_minutes > 0 else 1
    for i in range(scans):
        markets = fetch_live() if args.live else load_sample()
        if not markets:
            print("no markets fetched; scan skipped", file=sys.stderr)
        else:
            row = scan_once(markets, cfg, modifier=modifier,
                            orientation=args.orientation,
                            news_context=news_context)
            with log_path.open("a") as fh:
                fh.write(json.dumps(row) + "\n")
            print(f"{row['ts']} markets={row['markets']} "
                  f"paper_buys={row['paper_buys']} log={log_path} "
                  "(paper only, no orders)")
        if i + 1 < scans:
            time.sleep(args.interval_minutes * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

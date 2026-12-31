#!/usr/bin/env python3
"""Record live Polymarket prices to a local JSONL file, place no orders.

Closed Polymarket markets only show settled 1/0 prices, so a real entry
price has to be saved while the market is open. Each scan appends one
row per market. Public data, no key needed.

Examples:
  python3 record_snapshots.py                 # one scan, top 50 markets
  python3 record_snapshots.py --limit 200
  python3 record_snapshots.py --interval-minutes 60 --scans 24
"""
import argparse
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from agent import venues
from agent.recorder import append_snapshots


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--log", default="logs/polymarket_snapshots.jsonl")
    ap.add_argument("--limit", type=int, default=50,
                    help="markets per scan, by 24h volume (1-200)")
    ap.add_argument("--interval-minutes", type=float, default=0,
                    help="repeat scans at this interval (0 = once)")
    ap.add_argument("--scans", type=int, default=1,
                    help="number of scans when interval is set")
    args = ap.parse_args(argv)

    scans = args.scans if args.interval_minutes > 0 else 1
    total = 0
    for i in range(scans):
        try:
            markets = venues.polymarket_live(limit=args.limit)
        except Exception as e:
            print(f"scan failed, nothing recorded: {e}", file=sys.stderr)
        else:
            n = append_snapshots(args.log, markets)
            total += n
            print(f"recorded {n} markets to {args.log}")
        if i + 1 < scans:
            time.sleep(args.interval_minutes * 60)
    return 0 if total else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Append live market snapshots to a local JSONL file.

Gamma only shows settled 1/0 prices once a Polymarket market has closed,
so an honest entry price has to be written down while the market is
still open. Read-only: this module never fetches, signs or orders.
"""
import json
import pathlib
from datetime import datetime, timezone

FIELDS = ("venue", "market_id", "question", "yes_price", "no_price",
          "spread", "volume", "liquidity", "end_date", "group")


def snapshot_row(market, ts):
    """One JSON-ready row: the market as quoted at ts, no outcome fields."""
    row = {"ts": ts}
    row.update((name, getattr(market, name)) for name in FIELDS)
    return row


def append_snapshots(path, markets, ts=None):
    """Append one row per market, all with the same UTC timestamp.

    Returns the number of rows written. Existing rows are never changed.
    """
    ts = ts or datetime.now(timezone.utc).isoformat()
    lines = [json.dumps(snapshot_row(m, ts)) + "\n" for m in markets]
    if not lines:
        return 0
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.writelines(lines)
    return len(lines)

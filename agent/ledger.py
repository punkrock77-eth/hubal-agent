import datetime
import json
import math
import pathlib


def append_decisions(path, decisions):
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with p.open("a") as f:
        for d in decisions:
            row = d.to_dict()
            row["ts"] = ts
            row["paper_only"] = True
            f.write(json.dumps(row) + "\n")
    return len(decisions)


def daily_loss_state(path, today=None):
    """Return (realized_pnl_today, committed_stake_today) from the ledger.

    Rows are matched by UTC date of their ts field. committed stake is
    the sum of today's PAPER_BUY stakes; realized PnL sums numeric pnl
    fields when a scorer has written them. Missing/corrupt rows are
    ignored for PnL but a corrupt ledger never raises here: the daily
    cap must not crash a scan. A missing file means (0.0, 0.0).
    """
    p = pathlib.Path(path)
    if not p.exists():
        return 0.0, 0.0
    day = (today or datetime.datetime.now(datetime.timezone.utc).date()).isoformat()
    realized = 0.0
    committed = 0.0
    for line in p.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict) or not str(row.get("ts", "")).startswith(day):
            continue
        pnl = row.get("pnl")
        if isinstance(pnl, (int, float)) and not isinstance(pnl, bool) and math.isfinite(pnl):
            realized += float(pnl)
        if row.get("action") == "PAPER_BUY":
            stake = row.get("stake")
            if isinstance(stake, (int, float)) and not isinstance(stake, bool) \
                    and math.isfinite(stake) and stake > 0:
                committed += float(stake)
    return realized, committed

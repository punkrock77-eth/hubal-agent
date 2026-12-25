#!/usr/bin/env python3
"""Hubal Agent MCP server (stdio, standard library only).

Exposes read-only scan / paper tools to MCP clients such as Claude
Desktop or Cursor. There is deliberately NO auto-trade tool: an MCP
client must not be able to place orders through this server.

Tools:
  hubal_scan          scan sample or live public markets (read-only)
  hubal_paper_scan    same, recorded to the local paper ledger
  hubal_backtest      sample backtest per venue (synthetic, labelled)
  hubal_modes         explain scan / paper / auto-trade modes and gates

Protocol: newline-delimited JSON-RPC 2.0 over stdio (MCP stdio
transport). Implements initialize, ping, tools/list, tools/call and
ignores notifications. No network listener is opened.
"""
import json
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from agent import venues
from agent.backtest import run_backtest
from agent.config import Config
from agent.ledger import append_decisions, daily_loss_state
from agent.models import Market
from agent.strategy import (decide, apply_basket_cap, apply_correlation_cap,
                            apply_daily_loss_cap)

ROOT = pathlib.Path(__file__).parent
SERVER_INFO = {"name": "hubal-agent", "version": "0.2.0"}
PROTOCOL_VERSION = "2024-11-05"

TOOLS = [
    {
        "name": "hubal_scan",
        "description": "Scan prediction markets (read-only signals, no orders). "
                       "live=false uses labelled sample data; live=true reads "
                       "public Polymarket+Kalshi APIs.",
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "live": {"type": "boolean", "default": False},
                "top": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
                "min_edge": {"type": "number", "minimum": 0, "maximum": 0.5, "default": 0.03},
                "min_probability": {"type": "number", "minimum": 0, "maximum": 1, "default": 0},
                "max_probability": {"type": "number", "minimum": 0, "maximum": 1, "default": 1},
            },
        },
    },
    {
        "name": "hubal_paper_scan",
        "description": "Scan and record decisions to the local paper ledger. "
                       "Paper only; no orders are placed.",
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "live": {"type": "boolean", "default": False},
                "top": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
                "min_probability": {"type": "number", "minimum": 0, "maximum": 1, "default": 0},
                "max_probability": {"type": "number", "minimum": 0, "maximum": 1, "default": 1},
            },
        },
    },
    {
        "name": "hubal_backtest",
        "description": "Sample backtest per venue on labelled synthetic data. "
                       "Proves plumbing, not profitability. See BACKTEST-REAL.md "
                       "in the repo for the real-data run.",
        "inputSchema": {"type": "object", "properties": {},
                        "additionalProperties": False},
    },
    {
        "name": "hubal_modes",
        "description": "Explain Hubal Agent modes (scan/paper/auto-trade) and safety gates.",
        "inputSchema": {"type": "object", "properties": {},
                        "additionalProperties": False},
    },
]


def _validate_args(tool, args):
    """Enforce the advertised inputSchema server-side.

    The schema is not decoration: a client sending live="false" (string)
    must be rejected, not truthiness-coerced into a live fetch. Unknown
    keys, wrong types (bool is not int/number), non-finite numbers and
    out-of-range values all raise ValueError before any tool runs.
    """
    if not isinstance(args, dict):
        raise ValueError("arguments must be an object")
    schema = tool["inputSchema"]
    props = schema.get("properties", {})
    unknown = set(args) - set(props)
    if unknown:
        raise ValueError(f"unknown argument(s) for {tool['name']}: {sorted(unknown)}")
    for key, value in args.items():
        spec = props[key]
        kind = spec.get("type")
        if kind == "boolean" and not isinstance(value, bool):
            raise ValueError(f"{key} must be a boolean, got {type(value).__name__}")
        elif kind == "integer" and (isinstance(value, bool) or not isinstance(value, int)):
            raise ValueError(f"{key} must be an integer, got {type(value).__name__}")
        elif kind == "number" and (isinstance(value, bool)
                                   or not isinstance(value, (int, float))
                                   or not math.isfinite(value)):
            raise ValueError(f"{key} must be a finite number")
        elif kind == "string" and not isinstance(value, str):
            raise ValueError(f"{key} must be a string")
        if kind in ("integer", "number"):
            if "minimum" in spec and value < spec["minimum"]:
                raise ValueError(f"{key} must be >= {spec['minimum']}")
            if "maximum" in spec and value > spec["maximum"]:
                raise ValueError(f"{key} must be <= {spec['maximum']}")
    return args


def _load_sample(name):
    data = json.loads((ROOT / "data" / name).read_text())
    out = []
    for row in data:
        try:
            out.append(Market(**row))
        except (ValueError, TypeError):
            continue
    return out


def _markets(live):
    if not live:
        return _load_sample("sample_live.json"), "sample (labelled synthetic)"
    markets, notes = [], []
    for fn in (venues.polymarket_live, venues.kalshi_live):
        try:
            got = fn()
            markets += got
            notes.append(f"{fn.__name__}: {len(got)}")
        except Exception as e:  # venue down: report, do not crash the server
            notes.append(f"{fn.__name__}: FAILED ({e})")
    if not markets:
        return _load_sample("sample_live.json"), "live fetch failed, sample fallback; " + "; ".join(notes)
    return markets, "live public APIs; " + "; ".join(notes)


def _scan(args, paper=False):
    cfg = Config(mode="paper" if paper else "scan")
    cfg.top = int(args.get("top", 10))
    if "min_edge" in args:
        cfg.risk.min_edge = float(args["min_edge"])
    cfg.risk.min_probability = float(args.get("min_probability", 0))
    cfg.risk.max_probability = float(args.get("max_probability", 1))
    cfg.validate()
    markets, source = _markets(args.get("live", False))
    r = cfg.risk
    decisions = [decide(m, bankroll=r.bankroll, min_edge=r.min_edge,
                        max_stake_pct=r.max_stake_pct, min_liquidity=r.min_liquidity,
                        max_spread=r.max_spread, min_probability=r.min_probability,
                        max_probability=r.max_probability) for m in markets]
    decisions.sort(key=lambda d: d.edge, reverse=True)
    apply_correlation_cap(decisions, r.bankroll, r.max_group_exposure_pct)
    apply_basket_cap(decisions, r.bankroll, r.max_total_exposure_pct)
    realized_today, committed_today = daily_loss_state(
        str(ROOT / "logs" / "paper_ledger.jsonl"))
    apply_daily_loss_cap(decisions, r.bankroll, r.max_daily_loss_pct,
                         realized_pnl_today=realized_today,
                         committed_stake_today=committed_today)
    lines = [f"Hubal Agent {'paper' if paper else 'scan'} | source: {source} | "
             f"markets: {len(markets)} | band [{r.min_probability}, {r.max_probability}]",
             "Signals only. No orders placed. Heuristic edge is not proven."]
    for d in decisions[:cfg.top]:
        lines.append(f"[{d.venue}] {d.action} {d.side} implied={d.implied:.3f} "
                     f"fair={d.fair:.3f} edge={d.edge:+.3f} stake={d.stake:.2f} | {d.question[:90]}")
    if paper:
        ledger = str(ROOT / "logs" / "paper_ledger.jsonl")
        n = append_decisions(ledger, decisions)
        lines.append(f"Logged {n} paper decisions to {ledger}")
    return "\n".join(lines)


def call_tool(name, args):
    tool = next((t for t in TOOLS if t["name"] == name), None)
    if tool is None:
        raise ValueError(f"unknown tool: {name}")
    args = _validate_args(tool, {} if args is None else args)
    if name == "hubal_scan":
        return _scan(args, paper=False)
    if name == "hubal_paper_scan":
        return _scan(args, paper=True)
    if name == "hubal_backtest":
        out = []
        for fname in ("sample_polymarket_resolved.json", "sample_kalshi_resolved.json",
                      "sample_predict_resolved.json"):
            out.append(json.dumps(run_backtest(_load_sample(fname)), indent=2))
        out.append("NOTE: synthetic sample data, labelled in data files. "
                   "Real-data results: BACKTEST-REAL.md.")
        return "\n".join(out)
    if name == "hubal_modes":
        return ("scan (default): read-only live prediction scanning, signals only, no keys.\n"
                "paper: signals recorded to a local paper ledger, no orders.\n"
                "auto-trade: opt-in CLI only (--mode auto-trade --i-understand-live-risk), "
                "needs your own env credentials, risk limits and kill switch; no order "
                "implementation ships in the repo and there is no MCP auto-trade tool.")
    raise ValueError(f"unknown tool: {name}")  # unreachable, kept for clarity


def handle(request):
    method = request.get("method", "")
    req_id = request.get("id")
    if req_id is None:  # notification, no response
        return None
    try:
        if method == "initialize":
            result = {"protocolVersion": PROTOCOL_VERSION,
                      "capabilities": {"tools": {}},
                      "serverInfo": SERVER_INFO}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            params = request.get("params") or {}
            text = call_tool(params.get("name", ""), params.get("arguments") or {})
            result = {"content": [{"type": "text", "text": text}], "isError": False}
        else:
            return {"jsonrpc": "2.0", "id": req_id,
                    "error": {"code": -32601, "message": f"method not found: {method}"}}
    except Exception as e:
        if method == "tools/call":
            result = {"content": [{"type": "text", "text": f"error: {e}"}], "isError": True}
        else:
            return {"jsonrpc": "2.0", "id": req_id,
                    "error": {"code": -32603, "message": str(e)}}
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            continue
        response = handle(request)
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

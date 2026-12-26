"""Opt-in auto-trade framework: dry-run by default, mock transport only.

Honest scope (26 Dec 2026): this module lets a user *configure*
auto-trade with every safety gate in force, and proves the full
decision -> gate -> order-log path against a mock transport that
sends nothing. No real venue order transport ships in this repo:
Polymarket CLOB and Kalshi order APIs need user-specific signing
(EIP-712 / RSA) that must be implemented and tested by the account
owner with their own keys, on testnet/paper first. Requesting live
execution from the shipped code refuses, loudly.

Gates, all mandatory, checked on every order:
- explicit mode + risk acknowledgement + typed confirmation
  (--confirm-auto-trade flag or HUBAL_AUTO_TRADE_CONFIRM=1 env)
- kill switch (env or KILL_SWITCH file), rechecked per order
- per-trade stake cap, session total-exposure cap, daily committed
  cap (today's order log + this session), all from RiskLimits
- credentials only ever read from environment variables by a
  user-written transport; values are never logged here
- every accepted or refused order appended to a local JSONL order log
"""
import datetime
import json
import os
import pathlib

from .config import kill_switch_engaged
from .parameters import CONFIRMED_MAX_STAKE_PCT

CONFIRM_ENV = "HUBAL_AUTO_TRADE_CONFIRM"


class AutoTradeRefused(RuntimeError):
    pass


class MockTransport:
    """Records order intents in memory. Sends nothing, ever."""

    name = "mock (no network, no orders)"

    def __init__(self):
        self.sent = []

    def send(self, intent):
        self.sent.append(dict(intent))
        return {"status": "mock-recorded", "order_placed": False,
                "transport": self.name}


def confirmation_given(config):
    if getattr(config, "auto_trade_confirmed", False):
        return True
    return os.environ.get(CONFIRM_ENV, "").strip().lower() in (
        "1", "true", "yes", "on")


def _today_committed(order_log):
    """Sum of stakes already logged today (UTC) in the order log."""
    p = pathlib.Path(order_log)
    if not p.exists():
        return 0.0
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    total = 0.0
    for line in p.read_text().splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if str(row.get("ts", "")).startswith(today) and \
                row.get("status") in ("dry-run", "mock-recorded", "live"):
            total += float(row.get("stake") or 0.0)
    return total


class AutoTrader:
    """Gate + log wrapper around a transport. Dry-run unless a
    user-written live transport is supplied in code (never via CLI)."""

    def __init__(self, config, transport=None):
        self.config = config
        self.transport = transport or MockTransport()
        self.session_committed = 0.0

    # -- gates ------------------------------------------------------
    def preflight(self):
        cfg = self.config
        if cfg.mode != "auto-trade":
            raise AutoTradeRefused(
                "mode is not auto-trade (default OFF); refusing")
        if not cfg.live_risk_acknowledged:
            raise AutoTradeRefused(
                "missing --i-understand-live-risk; refusing")
        if not confirmation_given(cfg):
            raise AutoTradeRefused(
                "missing confirmation: pass --confirm-auto-trade or set "
                f"{CONFIRM_ENV}=1 after reading INSTALL.md auto-trade "
                "section; refusing")
        if kill_switch_engaged():
            raise AutoTradeRefused("kill switch engaged; refusing")
        cfg.risk.validate()
        return True

    def _check_limits(self, decision):
        risk = self.config.risk
        stake = float(decision.stake)
        if stake <= 0:
            raise AutoTradeRefused("stake must be positive; refusing")
        strong = "STRONG_CONFIRMED" in (decision.reason_codes or [])
        cap_pct = max(risk.max_stake_pct, CONFIRMED_MAX_STAKE_PCT) \
            if strong else risk.max_stake_pct
        if stake > cap_pct * risk.bankroll + 1e-9:
            raise AutoTradeRefused(
                f"stake {stake:.2f} exceeds per-trade cap "
                f"{cap_pct:.0%} of bankroll {risk.bankroll:.2f}; refusing")
        exposure = self.session_committed + stake
        if exposure > risk.max_total_exposure_pct * risk.bankroll + 1e-9:
            raise AutoTradeRefused(
                f"total exposure {exposure:.2f} exceeds cap "
                f"{risk.max_total_exposure_pct:.0%} of bankroll; refusing")
        daily = _today_committed(self.config.order_log) + stake
        if daily > risk.max_daily_loss_pct * risk.bankroll + 1e-9:
            raise AutoTradeRefused(
                f"daily committed {daily:.2f} exceeds daily cap "
                f"{risk.max_daily_loss_pct:.0%} of bankroll; refusing")

    # -- execution --------------------------------------------------
    def _log(self, row):
        p = pathlib.Path(self.config.order_log)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a") as f:
            f.write(json.dumps(row) + "\n")

    def execute(self, decision):
        """Dry-run/mock path. Live requests refuse: no venue order
        transport ships in this repo (see module docstring)."""
        self.preflight()
        intent = {
            "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "venue": decision.venue, "market_id": decision.market_id,
            "side": decision.side, "stake": float(decision.stake),
            "implied": decision.implied, "fair": decision.fair,
            "dry_run": bool(self.config.auto_trade_dry_run),
        }
        try:
            self._check_limits(decision)
        except AutoTradeRefused as e:
            self._log({**intent, "status": "refused", "reason": str(e),
                       "order_placed": False})
            raise
        if not self.config.auto_trade_dry_run:
            reason = ("live execution requested but no venue order "
                      "transport ships in this repo; implement and "
                      "test your own adapter (testnet/paper first) "
                      "with your own keys. Refusing.")
            self._log({**intent, "status": "refused", "reason": reason,
                       "order_placed": False})
            raise AutoTradeRefused(reason)
        result = self.transport.send(intent)
        self.session_committed += float(decision.stake)
        row = {**intent, "status": "dry-run", "order_placed": False,
               "transport": self.transport.name}
        self._log(row)
        return {**result, "status": "dry-run", "order_placed": False,
                "stake": float(decision.stake),
                "market_id": decision.market_id}

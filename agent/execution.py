"""Execution adapters.

Default behaviour is dry-run: signals are printed (scan) or recorded to a
paper ledger (paper). Nothing in this repository can place a real order.

Auto-trade is an *interface*, disabled by default. To trade for real a
user must:
  1. pass --mode auto-trade --i-understand-live-risk explicitly,
  2. supply their OWN venue credentials via environment variables
     (never hardcode them, never commit them, never use anyone else's),
  3. keep the risk limits in agent/config.py in force, and
  4. implement a venue adapter subclass themselves (order signing is
     venue-specific and intentionally not shipped here),
  5. know the kill switch: set PREDICTION_MARKET_KILL_SWITCH=1 or create
     a KILL_SWITCH file in the working directory to halt auto-trade.

The shipped LiveTradingAdapter refuses to place orders. That is a safety
feature, not a missing feature: an unproven heuristic must not be wired
to real money by accident.
"""
from .config import credentials_present, kill_switch_engaged


class LiveTradingDisabled(RuntimeError):
    pass


class DryRunAdapter:
    """Scan/paper execution: records intent, places nothing."""

    name = "dry-run"

    def execute(self, decision):
        return {"status": "dry-run", "action": decision.action,
                "market_id": decision.market_id, "stake": decision.stake,
                "order_placed": False}


class LiveTradingAdapter:
    """Interface for a user-implemented venue adapter. Disabled as shipped."""

    name = "live (not implemented)"

    def __init__(self, config):
        self.config = config

    def preflight(self):
        """All gates must pass before any subclass may place an order."""
        cfg = self.config
        if cfg.mode != "auto-trade":
            raise LiveTradingDisabled("mode is not auto-trade; refusing live execution")
        if not cfg.live_risk_acknowledged:
            raise LiveTradingDisabled(
                "missing --i-understand-live-risk; refusing live execution")
        if kill_switch_engaged():
            raise LiveTradingDisabled("kill switch engaged; refusing live execution")
        present = credentials_present()
        if not any(present.values()):
            raise LiveTradingDisabled(
                "no venue credentials in environment "
                "(PREDICTION_MARKET_API_KEY / _API_SECRET / _PRIVATE_KEY); "
                "supply your own keys via env, never in code or config files")
        cfg.risk.validate()
        return True

    def execute(self, decision):
        self.preflight()
        raise LiveTradingDisabled(
            "no venue order implementation ships with this repository. "
            "Implement a LiveTradingAdapter subclass with your own keys, "
            "test it in paper mode first, and keep risk limits + kill "
            "switch in force. See examples/custom_adapter.py.")


def adapter_for(config):
    if config.mode == "auto-trade":
        from .autotrade import AutoTrader
        return AutoTrader(config)
    return DryRunAdapter()

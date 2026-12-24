"""Example: implementing your own auto-trade venue adapter.

This file places NO orders. It shows the shape a user-written adapter
must take, and every safety gate that must stay in force:

- your own credentials, read from environment variables at runtime
  (never hardcoded, never committed, never shared)
- preflight() gates: explicit auto-trade mode, risk acknowledgement,
  kill switch, credential presence, validated risk limits
- per-order stake already capped by the strategy (half-Kelly, <=2%)

Venue order signing (e.g. Polymarket CLOB, Kalshi RSA signing) is
intentionally not included. If you add it, test in paper mode first,
start with the smallest possible stake, and keep the kill switch handy:
    PREDICTION_MARKET_KILL_SWITCH=1   (or create a KILL_SWITCH file)
"""
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from agent.execution import LiveTradingAdapter


class MyVenueAdapter(LiveTradingAdapter):
    name = "my-venue (example, places nothing)"

    def execute(self, decision):
        self.preflight()  # mode, acknowledgement, kill switch, keys, limits
        # Read YOUR key at runtime; never log it, never return it.
        _api_key = os.environ.get("PREDICTION_MARKET_API_KEY")
        if not _api_key:
            raise RuntimeError("set PREDICTION_MARKET_API_KEY in your environment")
        # TODO(you): sign and submit the order with your venue's API here.
        # Until then, refuse -- an example must not trade by accident.
        raise NotImplementedError(
            "example adapter places no orders; implement venue signing yourself")

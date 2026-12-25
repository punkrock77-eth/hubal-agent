"""Paper race demo: deterministic ticks, no network, no orders.

Replays the two failure shapes from the real predicted.gg paper races
(Dec 2026): a stop that only checks per 15-minute tick and overshoots,
and a quiet book whose MPPM is dragged by fees and variance.
Run: python3 examples/race_demo.py
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from agent.race import RaceConfig, race_stake, simulate_race

cfg = RaceConfig()  # $100k paper, 0.1% fee/trade, gamma=10, 15-min ticks

# Sizing first: edge must clear the entry fee before Kelly even runs.
print("stake fair=0.9005 price=0.90:", race_stake(cfg, 0.9005, 0.90), "(fee eats edge)")
print("stake fair=0.95   price=0.90:", race_stake(cfg, 0.95, 0.90))

# Tidewater shape: one bad tick gaps through the drawdown stop.
ticks = [{"BTC": 100.0}, {"BTC": 99.0}, {"BTC": 92.0}, {"BTC": 95.0}]
tight = RaceConfig(drawdown_stop_pct=0.003)  # tight stop, like Tidewater's
r = simulate_race(tight, ticks, [(0, "BTC", 5000.0)])
print(f"\ngap-through-stop: final={r.final_equity} ({r.total_return_pct:+.2f}%) "
      f"mppm={r.mppm:.4f} fees={r.fees_paid} stopped={r.stopped_out} "
      f"at tick {r.stop_tick}, max_dd={r.max_drawdown_pct:.2f}%")
print("equity curve:", r.equity_curve)

# Harborlight shape: small steady gain, fees still visible.
ticks = [{"SPX": 100.0 + 0.05 * i} for i in range(20)]
r = simulate_race(cfg, ticks, [(0, "SPX", 1000.0)])
print(f"\nquiet book: final={r.final_equity} ({r.total_return_pct:+.4f}%) "
      f"mppm={r.mppm:.6f} fees={r.fees_paid} stopped={r.stopped_out}")
print("\nPaper simulation only. No orders, no keys, no proven edge.")

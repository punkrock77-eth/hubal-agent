"""Configuration: explicit mode, risk limits, environment-only secrets.

Modes
-----
scan        Default. Read-only live prediction scanning. No ledger writes
            are required, no orders, no keys.
paper       Same signals, recorded to a local paper ledger. No orders.
auto-trade  Opt-in only. Requires --i-understand-live-risk, the user's own
            venue credentials in environment variables, risk limits, and a
            kill switch that is not engaged. This repository ships no
            venue order implementation; see agent/execution.py.

Secrets are never read from config files and never logged. Only the
*presence* of a credential environment variable is checked.
"""
import json
import math
import os
import pathlib
from dataclasses import dataclass, field

from .parameters import DEFAULT_PROFILE, PROFILES

MODES = ("scan", "paper", "auto-trade")

# Environment variable *names* an auto-trade adapter may need. Values are
# supplied by the user in their own shell, never committed, never printed.
CREDENTIAL_ENV_VARS = (
    "PREDICTION_MARKET_API_KEY",
    "PREDICTION_MARKET_API_SECRET",
    "PREDICTION_MARKET_PRIVATE_KEY",
)
KILL_SWITCH_ENV = "PREDICTION_MARKET_KILL_SWITCH"
KILL_SWITCH_FILE = "KILL_SWITCH"  # create this file in cwd to halt auto-trade


def _finite(name, value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite")
    return value


@dataclass
class RiskLimits:
    # Aggressive profile is the default (user-set 26 Dec 2026);
    # moderate/conservative via RiskLimits.from_profile(name).
    profile: str = DEFAULT_PROFILE
    bankroll: float = 1000.0
    min_edge: float = 0.01          # active gate; confirmed candidates 0.005 (parameters.py)
    active_mode: bool = True        # confirmed thin-edge entries + aggressive confirmed sizing
    max_stake_pct: float = 0.02     # hard cap per market, fraction of bankroll
    max_total_exposure_pct: float = 0.15
    max_group_exposure_pct: float = 0.04  # per event/neg-risk group cap
    max_daily_loss_pct: float = 0.05
    # No drawdown stop, no profit target (user-set 26 Dec 2026).
    # max_daily_loss_pct above stays: a daily entry budget, not a
    # peak-to-trough halt.
    min_liquidity: float = 1000.0
    max_spread: float = 0.10
    min_probability: float = 0.0    # probability band filter, e.g. 0.79
    max_probability: float = 1.0    # e.g. 0.97

    @classmethod
    def from_profile(cls, name=DEFAULT_PROFILE, **overrides):
        if name not in PROFILES:
            raise ValueError(f"unknown profile {name!r}; "
                             f"choose from {sorted(PROFILES)}")
        prof = PROFILES[name]
        kw = {"profile": name, "min_edge": prof["min_edge"],
              "max_stake_pct": prof["max_stake_pct"],
              "max_total_exposure_pct": prof["max_total_exposure_pct"]}
        kw.update(overrides)
        return cls(**kw).validate()

    def validate(self):
        if self.profile not in PROFILES:
            raise ValueError(f"unknown profile {self.profile!r}")
        if _finite("bankroll", self.bankroll) <= 0:
            raise ValueError("bankroll must be > 0")
        if not isinstance(self.active_mode, bool):
            raise ValueError("active_mode must be a bool")
        if not 0.0 <= _finite("min_edge", self.min_edge) <= 0.5:
            raise ValueError("min_edge must be in [0, 0.5]")
        for name in ("max_stake_pct", "max_total_exposure_pct", "max_daily_loss_pct",
                     "max_group_exposure_pct"):
            if not 0.0 < _finite(name, getattr(self, name)) <= 1.0:
                raise ValueError(f"{name} must be in (0, 1]")
        if self.max_stake_pct > self.max_total_exposure_pct:
            raise ValueError("max_stake_pct cannot exceed max_total_exposure_pct")
        if self.max_group_exposure_pct > self.max_total_exposure_pct:
            raise ValueError("max_group_exposure_pct cannot exceed max_total_exposure_pct")
        if _finite("min_liquidity", self.min_liquidity) < 0:
            raise ValueError("min_liquidity must be >= 0")
        if not 0.0 <= _finite("max_spread", self.max_spread) <= 1.0:
            raise ValueError("max_spread must be in [0, 1]")
        if not 0.0 <= _finite("min_probability", self.min_probability) <= 1.0:
            raise ValueError("min_probability must be in [0, 1]")
        if not 0.0 <= _finite("max_probability", self.max_probability) <= 1.0:
            raise ValueError("max_probability must be in [0, 1]")
        if self.min_probability > self.max_probability:
            raise ValueError("min_probability cannot exceed max_probability")
        return self


@dataclass
class Config:
    mode: str = "scan"
    risk: RiskLimits = field(default_factory=RiskLimits)
    top: int = 15
    ledger: str = "logs/paper_ledger.jsonl"
    live_risk_acknowledged: bool = False
    # Auto-trade: OFF unless mode="auto-trade" + acknowledgement +
    # confirmation; dry-run (mock transport, sends nothing) is the
    # default even then. Live requests refuse in shipped code.
    auto_trade_confirmed: bool = False
    auto_trade_dry_run: bool = True
    order_log: str = "logs/order_log.jsonl"
    webhook_url: str = None  # optional HTTPS alert webhook

    def validate(self):
        if self.mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}, got {self.mode!r}")
        if isinstance(self.top, bool) or not isinstance(self.top, int) or not 1 <= self.top <= 200:
            raise ValueError("top must be an integer in [1, 200]")
        self.risk.validate()
        return self


def load_config_file(path):
    """Load non-secret settings from JSON. Unknown keys are rejected so a
    typo cannot silently disable a risk limit."""
    data = json.loads(pathlib.Path(path).read_text())
    if not isinstance(data, dict):
        raise ValueError("config file must contain a JSON object")
    secret_like = [k for k in data if any(s in k.lower() for s in ("key", "secret", "password", "token"))]
    if secret_like:
        raise ValueError(
            f"refusing to load credentials from a config file ({secret_like}); "
            "use environment variables instead")
    cfg = Config()
    risk_keys = set(RiskLimits.__dataclass_fields__)
    for key, value in data.items():
        if key == "mode":
            cfg.mode = value
        elif key == "top":
            cfg.top = value
        elif key == "ledger":
            cfg.ledger = str(value)
        elif key == "order_log":
            cfg.order_log = str(value)
        elif key in ("auto_trade_confirmed", "auto_trade_dry_run"):
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be a bool")
            setattr(cfg, key, value)
        elif key == "risk" and isinstance(value, dict):
            unknown = set(value) - risk_keys
            if unknown:
                raise ValueError(f"unknown risk settings: {sorted(unknown)}")
            for rk, rv in value.items():
                setattr(cfg.risk, rk, rv)
        elif key in risk_keys:
            setattr(cfg.risk, key, value)
        else:
            raise ValueError(f"unknown config key: {key!r}")
    return cfg.validate()


def kill_switch_engaged(cwd=None):
    """Kill switch: env var set to a truthy value, or a KILL_SWITCH file."""
    if os.environ.get(KILL_SWITCH_ENV, "").strip().lower() in ("1", "true", "yes", "on"):
        return True
    return (pathlib.Path(cwd or ".") / KILL_SWITCH_FILE).exists()


def credentials_present():
    """Return {env_var_name: bool}. Values are never returned or logged."""
    return {name: bool(os.environ.get(name)) for name in CREDENTIAL_ENV_VARS}

"""Central configuration. Override via config.json."""
from dataclasses import dataclass, field
import json, os

PAIRS = {
    "EURUSD": dict(pip=0.0001, spread_pips=1.0),
    "GBPUSD": dict(pip=0.0001, spread_pips=1.2),
    "USDJPY": dict(pip=0.01,   spread_pips=1.0),
    "USDCHF": dict(pip=0.0001, spread_pips=1.5),
    "AUDUSD": dict(pip=0.0001, spread_pips=1.2),
    "NZDUSD": dict(pip=0.0001, spread_pips=1.5),
    "USDCAD": dict(pip=0.0001, spread_pips=1.5),
    "EURGBP": dict(pip=0.0001, spread_pips=1.5),
    "XAUUSD": dict(pip=0.1,    spread_pips=25.0),  # gold: 1 "pip" = 0.10
}

@dataclass
class RiskConfig:
    risk_per_trade_pct: float = 0.75      # must stay within 0.5 - 1.0
    min_rr: float = 1.5
    max_daily_loss_pct: float = 3.0
    max_drawdown_pct: float = 10.0
    max_open_trades: int = 3
    max_consecutive_losses: int = 4       # then trading is suspended
    min_confidence: float = 0.65

@dataclass
class CostConfig:
    commission_per_lot_usd: float = 7.0   # round turn
    slippage_pips: float = 0.3

@dataclass
class Config:
    risk: RiskConfig = field(default_factory=RiskConfig)
    costs: CostConfig = field(default_factory=CostConfig)
    active_pairs: list = field(default_factory=lambda: ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD"])
    mode: str = "manual"                 # "manual" | "auto"
    live_trading_enabled: bool = False   # must be explicitly turned on by the user
    initial_balance: float = 10_000.0

    @staticmethod
    def load(path="config.json"):
        cfg = Config()
        if os.path.exists(path):
            raw = json.load(open(path))
            for k, v in raw.items():
                if k == "risk": cfg.risk = RiskConfig(**v)
                elif k == "costs": cfg.costs = CostConfig(**v)
                elif hasattr(cfg, k): setattr(cfg, k, v)
        if not (0.5 <= cfg.risk.risk_per_trade_pct <= 1.0):
            raise ValueError("risk_per_trade_pct must be between 0.5 and 1.0")
        return cfg

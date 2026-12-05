"""Risk engine. Capital preservation first. No martingale: size is a fixed % of CURRENT equity,
so it shrinks after losses and is never scaled up to 'recover'."""
from dataclasses import dataclass
from .config import RiskConfig, PAIRS

CONTRACT = {"XAUUSD": 100.0}  # oz per lot; FX = 100,000 units per lot

def contract_size(symbol): return CONTRACT.get(symbol, 100_000.0)

def usd_per_price_unit(symbol, price, eurgbp_gbpusd=1.27):
    """USD value of a 1.0 price move for 1 unit of base (approximation using the quote currency)."""
    q = symbol[3:] if symbol != "XAUUSD" else "USD"
    if q == "USD": return 1.0
    if q in ("JPY", "CHF", "CAD"): return 1.0 / price
    if q == "GBP": return eurgbp_gbpusd
    return 1.0

def position_size_lots(symbol, equity, risk_pct, entry, sl, lot_step=0.01, max_lots=50.0):
    dist = abs(entry - sl)
    if dist <= 0: return 0.0
    risk_usd = equity * risk_pct / 100
    loss_per_lot = dist * contract_size(symbol) * usd_per_price_unit(symbol, entry)
    lots = int(round(risk_usd / loss_per_lot / lot_step, 6)) * lot_step     # round DOWN (float-safe)
    return round(min(max(lots, 0.0), max_lots), 2)

@dataclass
class Decision:
    allowed: bool; reason: str = ""; lots: float = 0.0

class RiskManager:
    def __init__(self, cfg: RiskConfig, starting_equity: float):
        self.cfg = cfg; self.peak = starting_equity; self.day_start_equity = starting_equity
        self.day = None; self.consec_losses = 0; self.suspended = False; self.suspend_reason = ""
        self.emergency_stop = False

    def on_new_day(self, day, equity):
        if day != self.day: self.day = day; self.day_start_equity = equity

    def record_close(self, pnl, equity):
        self.peak = max(self.peak, equity)
        self.consec_losses = self.consec_losses + 1 if pnl < 0 else 0
        if self.consec_losses >= self.cfg.max_consecutive_losses:
            self.suspend(f"{self.consec_losses} consecutive losses")

    def suspend(self, why): self.suspended, self.suspend_reason = True, why
    def resume(self): self.suspended, self.suspend_reason, self.consec_losses = False, "", 0   # manual only
    def kill(self): self.emergency_stop = True; self.suspend("emergency stop")

    def drawdown_pct(self, equity): return (self.peak - equity) / self.peak * 100 if self.peak else 0.0
    def daily_loss_pct(self, equity): return max(0.0, (self.day_start_equity - equity) / self.day_start_equity * 100)

    def check(self, symbol, action, entry, sl, tp, equity, open_trades):
        c = self.cfg
        if self.emergency_stop: return Decision(False, "emergency stop active")
        if self.suspended: return Decision(False, f"trading suspended: {self.suspend_reason}")
        if self.drawdown_pct(equity) >= c.max_drawdown_pct:
            self.suspend("max drawdown reached"); return Decision(False, "max drawdown reached")
        if self.daily_loss_pct(equity) >= c.max_daily_loss_pct: return Decision(False, "daily loss limit reached")
        if open_trades >= c.max_open_trades: return Decision(False, "max open trades")
        risk, reward = abs(entry - sl), abs(tp - entry)
        if risk <= 0 or reward / risk < c.min_rr: return Decision(False, "risk:reward below minimum")
        if (action == "BUY" and not (sl < entry < tp)) or (action == "SELL" and not (tp < entry < sl)):
            return Decision(False, "invalid SL/TP geometry")
        lots = position_size_lots(symbol, equity, c.risk_per_trade_pct, entry, sl)
        if lots < 0.01: return Decision(False, "stop too wide for risk budget (lot < 0.01)")
        return Decision(True, "ok", lots)

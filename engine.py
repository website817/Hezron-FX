"""Trading engine: analyse -> signal -> risk check -> (manual: pending confirmation | auto: execute on demo)."""
import time, uuid
from .config import Config, PAIRS
from . import strategy as st
from .risk import RiskManager

class Engine:
    def __init__(self, cfg: Config, broker, store=None, news=None, params=None):
        self.cfg, self.broker, self.store, self.news = cfg, broker, store, news
        self.params = params or st.StrategyParams()
        self.risk = RiskManager(cfg.risk, broker.account()["equity"])
        self.pending = {}; self.last_signals = {}

    def _log(self, action, detail=""):
        if self.store: self.store.audit("engine", action, detail)

    def on_bar(self, symbol, df, htf_df=None):
        """Call once per CLOSED bar. df = history up to the last closed bar."""
        if symbol not in self.cfg.active_pairs: return None
        acc = self.broker.account(); self.risk.on_new_day(df.index[-1].date(), acc["equity"])
        sig = st.evaluate(symbol, df, PAIRS[symbol]["pip"], self.params, self.news, htf_df, self.cfg.risk.min_confidence)
        self.last_signals[symbol] = dict(sig.__dict__, time=str(df.index[-1]))
        if sig.action == "HOLD": return sig
        dec = self.risk.check(symbol, sig.action, sig.entry, sig.sl, sig.tp, acc["equity"], len(self.broker.open_positions()))
        if not dec.allowed:
            sig.blocked = dec.reason; self._log("signal_blocked", dict(symbol=symbol, reason=dec.reason)); return sig
        if self.broker.is_live and not self.cfg.live_trading_enabled:
            sig.blocked = "live trading not enabled"; return sig
        order = dict(symbol=symbol, side=sig.action, lots=dec.lots, sl=sig.sl, tp=sig.tp, price=sig.entry)
        if self.cfg.mode == "auto" and not self.broker.is_live:      # auto only on demo; live always needs a human
            self._execute(order)
        else:
            oid = uuid.uuid4().hex[:8]; self.pending[oid] = dict(order, created=time.time()); sig.reasons.append(f"pending:{oid}")
            self._log("pending_created", dict(id=oid, **order))
        return sig

    def confirm(self, oid, actor="admin"):
        order = self.pending.pop(oid); self._log("trade_confirmed", dict(id=oid, actor=actor)); return self._execute(order)

    def _execute(self, o):
        pos = self.broker.place_order(o["symbol"], o["side"], o["lots"], o["sl"], o["tp"], o["price"], confirmed=True)
        self._log("order_placed", pos); return pos

    def emergency_stop(self, actor="admin"):
        self.risk.kill(); self.pending.clear()
        for p in self.broker.open_positions(): self.broker.close_position(p["ticket"], p.get("entry"))
        self._log("EMERGENCY_STOP", dict(actor=actor))

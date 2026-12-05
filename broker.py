"""Brokers. PaperBroker = demo simulation. MT5Broker = MetaTrader 5 (Windows). Live is double-locked."""
import itertools, time
from abc import ABC, abstractmethod
from .config import PAIRS
from . import risk as rk

class LiveTradingLocked(Exception): pass

class Broker(ABC):
    is_live = False
    @abstractmethod
    def account(self) -> dict: ...
    @abstractmethod
    def open_positions(self) -> list: ...
    @abstractmethod
    def place_order(self, symbol, side, lots, sl, tp, price=None, confirmed=False) -> dict: ...
    @abstractmethod
    def close_position(self, ticket, price=None) -> dict: ...

class PaperBroker(Broker):
    def __init__(self, balance=10_000.0, commission_per_lot=7.0):
        self.balance = balance; self.commission = commission_per_lot
        self.positions = {}; self.history = []; self._ids = itertools.count(1)

    def _unrealized(self, p, price):
        s = 1 if p["side"] == "BUY" else -1
        return s * (price - p["entry"]) * rk.contract_size(p["symbol"]) * p["lots"] * rk.usd_per_price_unit(p["symbol"], price)

    def account(self, prices=None):
        up = sum(self._unrealized(p, (prices or {}).get(p["symbol"], p["entry"])) for p in self.positions.values())
        return dict(balance=round(self.balance, 2), equity=round(self.balance + up, 2), unrealized=round(up, 2), mode="DEMO")

    def open_positions(self): return list(self.positions.values())

    def place_order(self, symbol, side, lots, sl, tp, price=None, confirmed=False):
        if not confirmed: raise PermissionError("trade execution requires explicit confirmation")
        t = next(self._ids)
        self.positions[t] = dict(ticket=t, symbol=symbol, side=side, lots=lots, entry=price, sl=sl, tp=tp, opened=time.time())
        return self.positions[t]

    def close_position(self, ticket, price=None):
        p = self.positions.pop(ticket); pnl = self._unrealized(p, price) - self.commission * p["lots"]
        self.balance += pnl; rec = {**p, "exit": price, "pnl": round(pnl, 2), "closed": time.time()}
        self.history.append(rec); return rec

    def check_exits(self, symbol, bar_high, bar_low):
        """Apply SL/TP to a new bar (SL first if both touched)."""
        out = []
        for p in list(self.positions.values()):
            if p["symbol"] != symbol: continue
            b = p["side"] == "BUY"
            if (b and bar_low <= p["sl"]) or (not b and bar_high >= p["sl"]): out.append(self.close_position(p["ticket"], p["sl"]))
            elif (b and bar_high >= p["tp"]) or (not b and bar_low <= p["tp"]): out.append(self.close_position(p["ticket"], p["tp"]))
        return out

class MT5Broker(Broker):
    """Real MetaTrader 5 connection. Refuses non-demo accounts unless live is unlocked in config AND an
    explicit per-session phrase is supplied. Credentials come from env vars, never from the code or UI."""
    LIVE_PHRASE = "I AUTHORIZE LIVE TRADING WITH REAL MONEY"

    def __init__(self, login, password, server, live_enabled=False, live_phrase=""):
        import MetaTrader5 as mt5
        self.mt5 = mt5
        if not mt5.initialize(login=int(login), password=password, server=server):
            raise RuntimeError(f"MT5 initialize failed: {mt5.last_error()}")
        info = mt5.account_info()
        self.is_live = info.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO
        if self.is_live and not (live_enabled and live_phrase == self.LIVE_PHRASE):
            mt5.shutdown(); raise LiveTradingLocked("Live account detected. Enable live_trading_enabled and supply the authorization phrase.")

    def account(self):
        i = self.mt5.account_info(); return dict(balance=i.balance, equity=i.equity, unrealized=i.profit, mode="LIVE" if self.is_live else "DEMO")

    def open_positions(self):
        return [dict(ticket=p.ticket, symbol=p.symbol, side="BUY" if p.type == 0 else "SELL", lots=p.volume,
                     entry=p.price_open, sl=p.sl, tp=p.tp, profit=p.profit) for p in (self.mt5.positions_get() or [])]

    def place_order(self, symbol, side, lots, sl, tp, price=None, confirmed=False):
        if not confirmed: raise PermissionError("trade execution requires explicit confirmation")
        m = self.mt5; tick = m.symbol_info_tick(symbol)
        req = dict(action=m.TRADE_ACTION_DEAL, symbol=symbol, volume=float(lots), sl=float(sl), tp=float(tp),
                   type=m.ORDER_TYPE_BUY if side == "BUY" else m.ORDER_TYPE_SELL,
                   price=tick.ask if side == "BUY" else tick.bid, deviation=10, magic=424242,
                   comment="HEZRON-AI", type_time=m.ORDER_TIME_GTC, type_filling=m.ORDER_FILLING_IOC)
        r = m.order_send(req)
        if r.retcode != m.TRADE_RETCODE_DONE: raise RuntimeError(f"order rejected: {r.retcode} {r.comment}")
        return dict(ticket=r.order, symbol=symbol, side=side, lots=lots, entry=r.price, sl=sl, tp=tp)

    def close_position(self, ticket, price=None):
        m = self.mt5; p = m.positions_get(ticket=ticket)[0]; tick = m.symbol_info_tick(p.symbol)
        buy = p.type == 0
        r = m.order_send(dict(action=m.TRADE_ACTION_DEAL, symbol=p.symbol, volume=p.volume, position=ticket,
                              type=m.ORDER_TYPE_SELL if buy else m.ORDER_TYPE_BUY, price=tick.bid if buy else tick.ask,
                              deviation=10, magic=424242, type_filling=m.ORDER_FILLING_IOC))
        return dict(ticket=ticket, retcode=r.retcode)

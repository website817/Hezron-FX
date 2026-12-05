"""Signal engine. Never trades on one indicator: needs agreement across independent groups."""
from dataclasses import dataclass, field
from . import indicators as ind, analysis as an

@dataclass
class Signal:
    symbol: str; action: str; confidence: float
    entry: float = 0.0; sl: float = 0.0; tp: float = 0.0
    reasons: list = field(default_factory=list); blocked: str = ""

@dataclass
class StrategyParams:
    atr_sl_mult: float = 1.5
    rr: float = 2.0
    min_groups: int = 3          # groups (trend / momentum / structure / price-action) that must agree
    min_adx: float = 18.0
    min_atr_pips: float = 3.0    # avoid dead markets
    max_atr_pct_of_price: float = 0.01

def _score(row, ctx, higher_tf_bias):
    """Return (buy_votes, sell_votes, reasons) as dict group->direction weight in [-1,1]."""
    g, r = {}, []
    # TREND
    t = 0
    if row.ema20 > row.ema50 > row.ema100: t += 1
    if row.ema20 < row.ema50 < row.ema100: t -= 1
    if row.close > row.ema200: t += 0.5
    if row.close < row.ema200: t -= 0.5
    if row.adx > ctx["min_adx"]: t += 0.5 if row.pdi > row.mdi else -0.5
    g["trend"] = max(-1, min(1, t / 2)); r.append(f"trend={g['trend']:+.2f}")
    # MOMENTUM
    m = 0
    if row.macd > row.macd_sig and row.macd_hist > 0: m += 1
    if row.macd < row.macd_sig and row.macd_hist < 0: m -= 1
    if 50 < row.rsi < 70: m += 0.5
    if 30 < row.rsi < 50: m -= 0.5
    if row.stoch_k > row.stoch_d and row.stoch_k < 80: m += 0.5
    if row.stoch_k < row.stoch_d and row.stoch_k > 20: m -= 0.5
    g["momentum"] = max(-1, min(1, m / 2)); r.append(f"momentum={g['momentum']:+.2f}")
    # STRUCTURE (market structure + higher timeframe bias)
    s = {"up": 1, "down": -1, "range": 0}[ctx["structure"]] + higher_tf_bias
    g["structure"] = max(-1, min(1, s / 2)); r.append(f"structure={ctx['structure']},htf={higher_tf_bias:+d}")
    # PRICE ACTION / reversal triggers
    p = 0; pat = ctx["pattern"]; bo = ctx["breakout"]
    if pat in ("bullish_pin", "bullish_engulfing"): p += 1
    if pat in ("bearish_pin", "bearish_engulfing"): p -= 1
    if bo in ("breakout_up", "false_break_down"): p += 1
    if bo in ("breakout_down", "false_break_up"): p -= 1
    if ctx["near_support"] and row.close <= row.bb_lo * 1.001 and row.rsi < 35: p += 1   # reversal long
    if ctx["near_resistance"] and row.close >= row.bb_up * 0.999 and row.rsi > 65: p -= 1  # reversal short
    g["price_action"] = max(-1, min(1, p)); r.append(f"price_action={g['price_action']:+.2f} ({pat},{bo})")
    return g, r

def evaluate(symbol, df, pip, params=StrategyParams(), news=None, htf_df=None, min_conf=0.65):
    """df must contain ONLY closed bars (last row = last closed candle)."""
    if len(df) < 220: return Signal(symbol, "HOLD", 0, blocked="not enough history")
    d = ind.add_all(df); row = d.iloc[-1]
    if news is not None:
        hot, why = news.is_high_risk(symbol, d.index[-1])
        if hot: return Signal(symbol, "HOLD", 0, blocked=f"high-impact news: {why}")
    atr_pips = row.atr / pip
    if atr_pips < params.min_atr_pips: return Signal(symbol, "HOLD", 0, blocked="volatility too low")
    if row.atr / row.close > params.max_atr_pct_of_price: return Signal(symbol, "HOLD", 0, blocked="volatility too high")
    levels = an.support_resistance(d.iloc[-400:], atr_val=row.atr)
    lvl, dist = an.nearest_level(row.close, levels)
    near = dist < 0.7 * row.atr
    ctx = dict(min_adx=params.min_adx, structure=an.market_structure(d.iloc[-300:]),
               pattern=an.candle_patterns(d), breakout=an.breakout_state(d, row.atr),
               near_support=bool(near and lvl is not None and lvl <= row.close * 1.0005),
               near_resistance=bool(near and lvl is not None and lvl >= row.close * 0.9995))
    bias = 0
    if htf_df is not None and len(htf_df) > 210:
        h = ind.add_all(htf_df).iloc[-1]; bias = 1 if h.ema50 > h.ema200 else -1
    g, reasons = _score(row, ctx, bias)
    buys = [k for k, v in g.items() if v >= 0.25]; sells = [k for k, v in g.items() if v <= -0.25]
    if len(buys) >= params.min_groups and len(buys) > len(sells): action, grp = "BUY", buys
    elif len(sells) >= params.min_groups and len(sells) > len(buys): action, grp = "SELL", sells
    else: return Signal(symbol, "HOLD", 0, reasons=reasons, blocked="no multi-indicator agreement")
    conf = min(1.0, sum(abs(g[k]) for k in grp) / 4 + 0.1 * (len(grp) - params.min_groups))
    if conf < min_conf: return Signal(symbol, "HOLD", conf, reasons=reasons, blocked=f"confidence {conf:.2f} < {min_conf}")
    risk = params.atr_sl_mult * row.atr
    entry = float(row.close)
    sl = entry - risk if action == "BUY" else entry + risk
    tp = entry + params.rr * risk if action == "BUY" else entry - params.rr * risk
    return Signal(symbol, action, round(conf, 3), entry, float(sl), float(tp), reasons)

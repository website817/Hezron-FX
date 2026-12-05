"""Market structure: swings, support/resistance, supply/demand, candles, breakouts, liquidity."""
import numpy as np, pandas as pd

def swings(df, k=5):
    """Fractal swing highs/lows. A swing at i is only *confirmed* at i+k (returned index = confirmation bar)."""
    hi, lo = df.high.values, df.low.values
    highs, lows = [], []
    for i in range(k, len(df) - k):
        if hi[i] == hi[i-k:i+k+1].max(): highs.append((i, i + k, hi[i]))
        if lo[i] == lo[i-k:i+k+1].min(): lows.append((i, i + k, lo[i]))
    return highs, lows

def market_structure(df, k=5):
    """'up' (HH+HL), 'down' (LH+LL) or 'range', using confirmed swings only."""
    highs, lows = swings(df, k)
    if len(highs) < 2 or len(lows) < 2: return "range"
    hh = highs[-1][2] > highs[-2][2]; hl = lows[-1][2] > lows[-2][2]
    if hh and hl: return "up"
    if not hh and not hl: return "down"
    return "range"

def support_resistance(df, k=5, tol_atr=0.5, atr_val=None, max_levels=6):
    highs, lows = swings(df, k)
    pts = sorted([p[2] for p in highs] + [p[2] for p in lows])
    if not pts: return []
    tol = (atr_val if atr_val else df.close.diff().abs().mean()) * tol_atr
    clusters, cur = [], [pts[0]]
    for p in pts[1:]:
        if p - cur[-1] <= tol: cur.append(p)
        else: clusters.append(cur); cur = [p]
    clusters.append(cur)
    lv = sorted(((np.mean(c), len(c)) for c in clusters), key=lambda x: -x[1])[:max_levels]
    return sorted(l for l, _ in lv)

def nearest_level(price, levels):
    if not levels: return None, np.inf
    l = min(levels, key=lambda x: abs(x - price)); return l, abs(l - price)

def supply_demand_zones(df, atr_series, impulse_mult=1.8, lookback=300):
    """Zone = last opposite candle before an impulsive move (body > impulse_mult * ATR)."""
    d = df.iloc[-lookback:]; a = atr_series.iloc[-lookback:]
    zones = []
    for i in range(1, len(d)):
        body = d.close.iloc[i] - d.open.iloc[i]
        if abs(body) > impulse_mult * a.iloc[i-1]:
            b = d.iloc[i-1]
            kind = "demand" if body > 0 else "supply"
            zones.append(dict(kind=kind, low=float(b.low), high=float(b.high), time=str(d.index[i-1])))
    return zones[-8:]

def candle_patterns(df):
    """Returns the pattern name on the last closed bar (or None)."""
    if len(df) < 3: return None
    c, p = df.iloc[-1], df.iloc[-2]
    body = abs(c.close - c.open); rng = max(c.high - c.low, 1e-12)
    up_w = c.high - max(c.close, c.open); lo_w = min(c.close, c.open) - c.low
    if lo_w > 2*body and up_w < body and body/rng < 0.35: return "bullish_pin"
    if up_w > 2*body and lo_w < body and body/rng < 0.35: return "bearish_pin"
    if c.close > c.open and p.close < p.open and c.close >= p.open and c.open <= p.close: return "bullish_engulfing"
    if c.close < c.open and p.close > p.open and c.close <= p.open and c.open >= p.close: return "bearish_engulfing"
    if body/rng < 0.1: return "doji"
    return None

def breakout_state(df, atr_val, n=20):
    """'breakout_up/down' if last close clears the prior n-bar range; 'false_break_up/down' if it pierced and closed back."""
    prev = df.iloc[-n-1:-1]; c = df.iloc[-1]
    hi, lo = prev.high.max(), prev.low.min()
    if c.close > hi + 0.1*atr_val: return "breakout_up"
    if c.close < lo - 0.1*atr_val: return "breakout_down"
    if c.high > hi and c.close < hi: return "false_break_up"
    if c.low < lo and c.close > lo: return "false_break_down"
    return None

def liquidity_zones(df, k=5, tol=0.0003, lookback=300):
    """Equal highs / equal lows (clusters of stops)."""
    d = df.iloc[-lookback:]; highs, lows = swings(d, k)
    def eq(pts):
        out = []
        for i in range(len(pts)):
            for j in range(i+1, len(pts)):
                if abs(pts[i][2] - pts[j][2]) / pts[i][2] < tol: out.append(float((pts[i][2]+pts[j][2])/2))
        return sorted(set(round(x, 5) for x in out))[-4:]
    return dict(equal_highs=eq(highs), equal_lows=eq(lows))

def resample(df, rule):
    o = df.resample(rule).agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    return o.dropna()

"""Technical indicators (pandas/numpy). Value at t only uses data <= t (no look-ahead)."""
import numpy as np, pandas as pd

def sma(s, n): return s.rolling(n).mean()
def ema(s, n): return s.ewm(span=n, adjust=False).mean()

def rsi(close, n=14):
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1/n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1/n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    out = out.mask((dn == 0) & (up > 0), 100.0).mask((up == 0) & (dn > 0), 0.0)
    return out.fillna(50)

def macd(close, fast=12, slow=26, sig=9):
    line = ema(close, fast) - ema(close, slow)
    signal = ema(line, sig)
    return line, signal, line - signal

def bollinger(close, n=20, k=2.0):
    mid = sma(close, n); sd = close.rolling(n).std()
    return mid - k*sd, mid, mid + k*sd

def true_range(df):
    pc = df["close"].shift()
    return pd.concat([df.high - df.low, (df.high - pc).abs(), (df.low - pc).abs()], axis=1).max(axis=1)

def atr(df, n=14):
    return true_range(df).ewm(alpha=1/n, adjust=False).mean()

def stochastic(df, k=14, d=3):
    lo = df.low.rolling(k).min(); hi = df.high.rolling(k).max()
    kk = 100 * (df.close - lo) / (hi - lo).replace(0, np.nan)
    return kk, kk.rolling(d).mean()

def adx(df, n=14):
    up = df.high.diff(); dn = -df.low.diff()
    pdm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=df.index)
    mdm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=df.index)
    a = atr(df, n)
    pdi = 100 * pdm.ewm(alpha=1/n, adjust=False).mean() / a
    mdi = 100 * mdm.ewm(alpha=1/n, adjust=False).mean() / a
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1/n, adjust=False).mean(), pdi, mdi

def vwap(df):
    """Session VWAP (resets daily) from tick volume; typical price if no volume."""
    tp = (df.high + df.low + df.close) / 3
    if "volume" not in df or df["volume"].sum() == 0: return tp
    day = df.index.normalize()
    return (tp * df.volume).groupby(day).cumsum() / df.volume.groupby(day).cumsum()

def fibonacci(swing_low, swing_high, uptrend=True):
    rng = swing_high - swing_low
    return {l: (swing_high - rng*l if uptrend else swing_low + rng*l)
            for l in (0.236, 0.382, 0.5, 0.618, 0.786)}

def add_all(df):
    out = df.copy(); c = out.close
    for n in (20, 50, 100, 200): out[f"ema{n}"] = ema(c, n)
    out["sma50"] = sma(c, 50)
    out["rsi"] = rsi(c)
    out["macd"], out["macd_sig"], out["macd_hist"] = macd(c)
    out["bb_lo"], out["bb_mid"], out["bb_up"] = bollinger(c)
    out["atr"] = atr(out)
    out["stoch_k"], out["stoch_d"] = stochastic(out)
    out["adx"], out["pdi"], out["mdi"] = adx(out)
    out["vwap"] = vwap(out)
    return out

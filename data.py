"""Data loading. Real data: CSV (time,open,high,low,close,volume) or MT5. Synthetic data is for TESTING ONLY."""
import numpy as np, pandas as pd

def load_csv(path):
    df = pd.read_csv(path)
    tcol = next(c for c in df.columns if c.lower() in ("time", "datetime", "date", "timestamp"))
    df[tcol] = pd.to_datetime(df[tcol], utc=True); df = df.set_index(tcol).sort_index()
    df.columns = [c.lower() for c in df.columns]
    if "volume" not in df: df["volume"] = df.get("tick_volume", 0)
    return df[["open", "high", "low", "close", "volume"]].dropna()

def load_mt5(symbol, timeframe="H1", bars=20000):
    import MetaTrader5 as mt5   # Windows only; terminal must be running
    if not mt5.initialize(): raise RuntimeError(f"MT5 init failed: {mt5.last_error()}")
    tf = getattr(mt5, f"TIMEFRAME_{timeframe}")
    r = mt5.copy_rates_from_pos(symbol, tf, 0, bars)
    df = pd.DataFrame(r); df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
    df = df.set_index("time").rename(columns={"tick_volume": "volume"})
    return df[["open", "high", "low", "close", "volume"]]

def synthetic(n=6000, start=1.10, seed=0, freq="1h", vol=0.0004, regime_len=400):
    """Regime-switching random walk (trend / range). NOT market data: use only to test code paths."""
    rng = np.random.default_rng(seed); drift = 0.0; rets = []
    for i in range(n):
        if i % regime_len == 0: drift = rng.choice([-1, 0, 1]) * vol * 0.12
        rets.append(drift + rng.normal(0, vol))
    close = start * np.exp(np.cumsum(rets)); open_ = np.r_[start, close[:-1]]
    wick = np.abs(rng.normal(0, vol * 0.6, n)) * close
    high = np.maximum(open_, close) + wick; low = np.minimum(open_, close) - np.abs(rng.normal(0, vol * 0.6, n)) * close
    idx = pd.date_range("2022-01-03", periods=n, freq=freq, tz="UTC")
    return pd.DataFrame(dict(open=open_, high=high, low=low, close=close, volume=rng.integers(100, 1000, n)), index=idx)

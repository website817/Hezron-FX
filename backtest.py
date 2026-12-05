"""Event-driven backtester. Signals use closed bar i; fills happen at the OPEN of bar i+1 (no look-ahead).
Costs: spread, slippage, commission. If SL and TP are both inside one bar, SL is assumed hit first (conservative)."""
import numpy as np, pandas as pd, itertools
from .config import PAIRS, Config
from . import strategy as st, indicators as ind, risk as rk

def _metrics(trades, equity, init, bars_per_year=24*252):
    t = pd.DataFrame(trades)
    if t.empty: return dict(trades=0, net_profit=0.0, win_rate=0.0, profit_factor=0.0, sharpe=0.0, max_drawdown_pct=0.0, expectancy=0.0)
    gp, gl = t.pnl[t.pnl > 0].sum(), -t.pnl[t.pnl < 0].sum()
    eq = pd.Series(equity); r = eq.pct_change().dropna()
    dd = ((eq.cummax() - eq) / eq.cummax()).max() * 100
    return dict(trades=int(len(t)), net_profit=round(float(t.pnl.sum()), 2), win_rate=round(float((t.pnl > 0).mean()), 3),
                profit_factor=round(float(gp / gl) if gl > 0 else float("inf"), 3),
                sharpe=round(float(r.mean() / r.std() * np.sqrt(bars_per_year)) if r.std() > 0 else 0.0, 3),
                max_drawdown_pct=round(float(dd), 2), expectancy=round(float(t.pnl.mean()), 2))

def run_backtest(symbol, df, cfg: Config, params=None, news=None, htf_rule="4h", warmup=250, start_idx=None, end_idx=None):
    params = params or st.StrategyParams(); pip = PAIRS[symbol]["pip"]; spread = PAIRS[symbol]["spread_pips"] * pip
    slip = cfg.costs.slippage_pips * pip
    d_full = df
    from .analysis import resample
    htf_full = resample(df, htf_rule)
    lo = max(warmup, start_idx or 0); hi = end_idx or len(df) - 1
    equity = cfg.initial_balance; curve = [equity]; trades = []; pos = None
    rm = rk.RiskManager(cfg.risk, equity)
    for i in range(lo, hi):
        bar = df.iloc[i]; nxt = df.iloc[i + 1]; ts = df.index[i]
        rm.on_new_day(ts.date(), equity)
        # manage open position on bar i (entered at open of an earlier bar)
        if pos is not None and i > pos["entry_i"]:
            hi_b, lo_b = bar.high, bar.low
            if pos["side"] == "BUY":   # exits on BID
                hit_sl, hit_tp = lo_b <= pos["sl"], hi_b >= pos["tp"]
            else:                      # exits on ASK = price + spread
                hit_sl, hit_tp = hi_b + spread >= pos["sl"], lo_b + spread <= pos["tp"]
            exit_px = pos["sl"] - slip if (hit_sl and pos["side"] == "BUY") else pos["sl"] + slip if hit_sl else (pos["tp"] if hit_tp else None)
            if exit_px is not None:
                sign = 1 if pos["side"] == "BUY" else -1
                gross = sign * (exit_px - pos["entry"]) * rk.contract_size(symbol) * pos["lots"] * rk.usd_per_price_unit(symbol, exit_px)
                pnl = gross - cfg.costs.commission_per_lot_usd * pos["lots"]
                equity += pnl; rm.record_close(pnl, equity)
                trades.append(dict(entry_time=str(pos["time"]), exit_time=str(ts), side=pos["side"], lots=pos["lots"], pnl=pnl, symbol=symbol))
                pos = None
        curve.append(equity + 0.0)
        if pos is None:
            window = df.iloc[max(0, i - 600): i + 1]
            htf = htf_full[htf_full.index <= ts - pd.Timedelta(htf_rule)] .iloc[-400:]   # only fully closed HTF bars
            sig = st.evaluate(symbol, window, pip, params, news, htf, cfg.risk.min_confidence)
            if sig.action in ("BUY", "SELL"):
                entry = nxt.open + (spread + slip if sig.action == "BUY" else -slip)
                shift = entry - sig.entry
                sl, tp = sig.sl + shift, sig.tp + shift
                dec = rm.check(symbol, sig.action, entry, sl, tp, equity, 0)
                if dec.allowed:
                    pos = dict(side=sig.action, entry=entry, sl=sl, tp=tp, lots=dec.lots, entry_i=i + 1, time=df.index[i + 1])
    return dict(symbol=symbol, metrics=_metrics(trades, curve, cfg.initial_balance), trades=trades, equity=curve)

def walk_forward(symbol, df, cfg, grid=None, train_bars=3000, test_bars=1000, news=None,
                 min_oos_pf=1.2, min_oos_trades=30, max_oos_dd=15.0):
    """Optimise on each train window, evaluate untouched on the next test window.
    The strategy is ACCEPTED only if the stitched out-of-sample result clears the thresholds."""
    grid = grid or dict(atr_sl_mult=[1.2, 1.8], rr=[1.5, 2.0, 3.0])
    combos = [dict(zip(grid, v)) for v in itertools.product(*grid.values())]
    folds, oos_trades, oos_eq = [], [], [cfg.initial_balance]
    s = 0
    while s + train_bars + test_bars < len(df):
        tr = (s, s + train_bars); te = (s + train_bars, s + train_bars + test_bars)
        best, best_pf = None, -1
        for c in combos:
            m = run_backtest(symbol, df, cfg, st.StrategyParams(**c), news, start_idx=tr[0], end_idx=tr[1])["metrics"]
            score = m["profit_factor"] if m["trades"] >= 10 and np.isfinite(m["profit_factor"]) else 0
            if score > best_pf: best, best_pf = c, score
        best = best or combos[0]
        r = run_backtest(symbol, df, cfg, st.StrategyParams(**best), news, start_idx=te[0], end_idx=te[1])
        folds.append(dict(train=tr, test=te, params=best, train_pf=best_pf, oos=r["metrics"]))
        oos_trades += r["trades"]
        base = oos_eq[-1]; oos_eq += [base + (e - cfg.initial_balance) for e in r["equity"][1:]]
        s += test_bars
    agg = _metrics(oos_trades, oos_eq, cfg.initial_balance)
    ok = bool(agg["trades"] >= min_oos_trades and agg["profit_factor"] >= min_oos_pf and agg["max_drawdown_pct"] <= max_oos_dd)
    return dict(symbol=symbol, accepted=ok, oos=agg, folds=folds,
                verdict="ACCEPTED for demo trading" if ok else "REJECTED: failed out-of-sample thresholds")

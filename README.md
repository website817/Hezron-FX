# HEZRON AI FOREX TRADER (v0.1, demo-first)

Python trading engine + FastAPI backend + HTML dashboard. **Demo/paper trading only by default.**
No profit is claimed anywhere. Synthetic data in `data.py` is for testing code paths only.

## Install
```
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m hezron_fx.storage                            # prints a HEZRON_SECRET_KEY
export HEZRON_SECRET_KEY=<that key>
export HEZRON_ADMIN_PASSWORD='<10+ chars>'
uvicorn hezron_fx.api:app --reload                     # open http://127.0.0.1:8000  (user: admin)
```
## Test
`python -m unittest discover -s tests -v`   (19 tests: indicators, risk, strategy, news, safety, backtest)

## Backtest (real data required)
Export H1 candles from MT5 or your broker to CSV (`time,open,high,low,close,volume`), then
`python run_backtest.py data/EURUSD_H1.csv EURUSD`. A strategy is ACCEPTED only if walk-forward
out-of-sample results pass: >=30 trades, profit factor >=1.2, max drawdown <=15%.

## Demo trading
1. Default mode is **manual**: signals appear as pending orders; you click Confirm.
2. **Auto** mode executes on the paper/demo broker only. Live accounts always require manual confirmation.
3. For an MT5 *demo* account, create `MT5Broker(login, password, server)` (credentials from env vars).
Run demo for weeks and compare with the backtest before even considering live.

## Live (do not rush)
`MT5Broker` refuses real accounts unless `live_trading_enabled=true` in config.json AND the exact
authorization phrase is passed. Start with the minimum lot size.

## Risk rules enforced in code (risk.py)
0.5-1% risk/trade (config rejects other values), ATR stop-loss + take-profit, min R:R 1.5, daily loss limit 3%,
max drawdown 10% (auto-suspend), max 3 open trades, suspend after 4 consecutive losses, emergency stop,
sizing = % of current equity (shrinks after losses, never martingale).

## Known gaps (v0.1)
- `api.py` is written but NOT run here (FastAPI wasn't installable offline). Run it and report errors.
- No live price feed loop yet: wire `Engine.on_bar()` to MT5 bars (`data.load_mt5`) on each candle close.
- Closed paper trades are not yet persisted to SQLite by the API; economic calendar needs your CSV/provider.
- Backtest is slow (~30 s per 2,000 bars); indicators are recomputed per bar. Cache them next.
- ML (scikit-learn) is not used yet; add only after a rule-based baseline passes walk-forward.
- Cross-pair USD conversion for EURGBP is approximate.

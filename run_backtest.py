"""Usage: python run_backtest.py data/EURUSD_H1.csv EURUSD   (CSV: time,open,high,low,close,volume)"""
import sys, json
from hezron_fx.data import load_csv
from hezron_fx.config import Config
from hezron_fx.backtest import walk_forward
path, sym = sys.argv[1], sys.argv[2]
res = walk_forward(sym, load_csv(path), Config.load())
print(res["verdict"]); print(json.dumps(res["oos"], indent=2))
for f in res["folds"]: print(f["test"], f["params"], f["oos"])

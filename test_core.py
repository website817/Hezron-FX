import unittest, numpy as np, pandas as pd
from hezron_fx import indicators as ind, risk as rk, strategy as st, analysis as an
from hezron_fx.config import Config, RiskConfig
from hezron_fx.data import synthetic
from hezron_fx.broker import PaperBroker
from hezron_fx.engine import Engine
from hezron_fx.news import NewsFilter

class TestIndicators(unittest.TestCase):
    def test_rsi_bounds_and_trend(self):
        up = pd.Series(np.arange(1, 100, dtype=float)); r = ind.rsi(up)
        self.assertTrue((r >= 0).all() and (r <= 100).all()); self.assertGreater(r.iloc[-1], 90)
    def test_no_lookahead(self):
        df = synthetic(500, seed=3); full = ind.add_all(df); part = ind.add_all(df.iloc[:300])
        pd.testing.assert_series_equal(full.rsi.iloc[:300], part.rsi, check_names=False)
        pd.testing.assert_series_equal(full.atr.iloc[:300], part.atr, check_names=False)
        pd.testing.assert_series_equal(full.adx.iloc[:300], part.adx, check_names=False)
    def test_bollinger_order(self):
        c = synthetic(300).close; lo, mid, up = ind.bollinger(c)
        self.assertTrue((lo.dropna() <= mid.dropna()).all() and (mid.dropna() <= up.dropna()).all())
    def test_fib(self):
        f = ind.fibonacci(1.0, 2.0, True); self.assertAlmostEqual(f[0.5], 1.5); self.assertAlmostEqual(f[0.618], 1.382)

class TestRisk(unittest.TestCase):
    def test_sizing_risks_expected_amount(self):
        lots = rk.position_size_lots("EURUSD", 10_000, 1.0, 1.1000, 1.0950)   # 50 pips, $100 risk
        self.assertAlmostEqual(lots, 0.20, places=2)
        loss = 0.0050 * 100_000 * lots; self.assertLessEqual(loss, 100.0 + 1e-6)
    def test_jpy_and_gold_sizing_not_over_risk(self):
        l = rk.position_size_lots("USDJPY", 10_000, 0.75, 150.0, 149.5)
        self.assertLessEqual(0.5 * 100_000 * l / 150.0, 75.0 + 1e-6)
        g = rk.position_size_lots("XAUUSD", 10_000, 0.75, 2000.0, 1990.0)
        self.assertLessEqual(10.0 * 100 * g, 75.0 + 1e-6)
    def test_rejects_bad_rr_and_geometry(self):
        rm = rk.RiskManager(RiskConfig(), 10_000)
        self.assertFalse(rm.check("EURUSD", "BUY", 1.1, 1.095, 1.103, 10_000, 0).allowed)   # RR 0.6
        self.assertFalse(rm.check("EURUSD", "BUY", 1.1, 1.105, 1.11, 10_000, 0).allowed)    # SL above entry
    def test_daily_loss_and_drawdown_and_max_trades(self):
        rm = rk.RiskManager(RiskConfig(), 10_000); rm.on_new_day("d1", 10_000)
        self.assertFalse(rm.check("EURUSD", "BUY", 1.1, 1.095, 1.11, 9_650, 0).allowed)      # -3.5% day
        self.assertFalse(rm.check("EURUSD", "BUY", 1.1, 1.095, 1.11, 10_000, 3).allowed)     # max open
        rm2 = rk.RiskManager(RiskConfig(), 10_000); rm2.peak = 12_000; rm2.on_new_day("d", 10_500)
        self.assertFalse(rm2.check("EURUSD", "BUY", 1.1, 1.095, 1.11, 10_500, 0).allowed)   # 12.5% DD
        self.assertTrue(rm2.suspended)
    def test_suspension_after_consecutive_losses_and_no_size_increase(self):
        rm = rk.RiskManager(RiskConfig(max_consecutive_losses=3), 10_000); eq = 10_000; sizes = []
        for _ in range(3):
            sizes.append(rm.check("EURUSD", "BUY", 1.1, 1.095, 1.11, eq, 0).lots); eq -= 75; rm.record_close(-75, eq)
        self.assertTrue(rm.suspended); self.assertEqual(sizes, sorted(sizes, reverse=True))   # never scales up
        self.assertFalse(rm.check("EURUSD", "BUY", 1.1, 1.095, 1.11, eq, 0).allowed)
    def test_emergency_stop(self):
        rm = rk.RiskManager(RiskConfig(), 10_000); rm.kill()
        self.assertFalse(rm.check("EURUSD", "BUY", 1.1, 1.095, 1.11, 10_000, 0).allowed)
    def test_config_rejects_risk_outside_range(self):
        import json, tempfile, os
        p = os.path.join(tempfile.mkdtemp(), "c.json"); json.dump({"risk": {"risk_per_trade_pct": 3}}, open(p, "w"))
        with self.assertRaises(ValueError): Config.load(p)

class TestStrategyAndNews(unittest.TestCase):
    def test_hold_with_short_history(self):
        self.assertEqual(st.evaluate("EURUSD", synthetic(100), 0.0001).action, "HOLD")
    def test_signal_geometry_when_any(self):
        df = synthetic(1500, seed=5); found = 0
        for end in range(400, 1500, 25):
            s = st.evaluate("EURUSD", df.iloc[:end], 0.0001, min_conf=0.3)
            if s.action == "BUY": self.assertTrue(s.sl < s.entry < s.tp); found += 1
            if s.action == "SELL": self.assertTrue(s.tp < s.entry < s.sl); found += 1
        self.assertGreater(found, 0)
    def test_news_blocks_trading(self):
        df = synthetic(600, seed=2); t = df.index[-1]
        ev = pd.DataFrame([dict(time_utc=t + pd.Timedelta(minutes=10), currency="EUR", impact="high", title="ECB Rate Decision")])
        s = st.evaluate("EURUSD", df, 0.0001, news=NewsFilter(ev), min_conf=0.0)
        self.assertEqual(s.action, "HOLD"); self.assertIn("news", s.blocked)
    def test_patterns(self):
        idx = pd.date_range("2024-01-01", periods=3, freq="1h")
        df = pd.DataFrame(dict(open=[1.10, 1.10, 1.0980], high=[1.101, 1.1005, 1.1030], low=[1.099, 1.0975, 1.0975], close=[1.1005, 1.0985, 1.1020]), index=idx)
        self.assertEqual(an.candle_patterns(df), "bullish_engulfing")

class TestEngineSafety(unittest.TestCase):
    def test_execution_needs_confirmation_and_demo_auto(self):
        b = PaperBroker()
        with self.assertRaises(PermissionError): b.place_order("EURUSD", "BUY", 0.1, 1.09, 1.12, 1.1)
        cfg = Config(); e = Engine(cfg, b); df = synthetic(1500, seed=5)
        for end in range(400, 1500, 10):
            e.cfg.risk.min_confidence = 0.3; e.on_bar("EURUSD", df.iloc[:end])
        self.assertGreater(len(e.pending), 0); self.assertEqual(len(b.open_positions()), 0)   # manual: nothing auto-executed
    def test_emergency_stop_closes_and_blocks(self):
        b = PaperBroker(); cfg = Config(); e = Engine(cfg, b)
        b.place_order("EURUSD", "BUY", 0.1, 1.09, 1.12, 1.1, confirmed=True); e.emergency_stop()
        self.assertEqual(len(b.open_positions()), 0); self.assertTrue(e.risk.emergency_stop)
    def test_paper_broker_sl_tp(self):
        b = PaperBroker(); b.place_order("EURUSD", "BUY", 1.0, 1.09, 1.12, 1.10, confirmed=True)
        out = b.check_exits("EURUSD", 1.121, 1.095); self.assertEqual(len(out), 1); self.assertGreater(out[0]["pnl"], 0)

class TestBacktest(unittest.TestCase):
    def test_runs_and_reports_costs(self):
        from hezron_fx.backtest import run_backtest
        r = run_backtest("EURUSD", synthetic(900, seed=1), Config(), end_idx=800)
        for k in ("trades", "profit_factor", "sharpe", "max_drawdown_pct", "win_rate"): self.assertIn(k, r["metrics"])
        self.assertEqual(len(r["trades"]), r["metrics"]["trades"])

if __name__ == "__main__": unittest.main(verbosity=2)

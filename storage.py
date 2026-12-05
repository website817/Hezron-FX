"""SQLite storage: trades, pending signals, audit log. Plus Fernet encryption for stored secrets."""
import sqlite3, json, time, os
from cryptography.fernet import Fernet

class Store:
    def __init__(self, path="hezron.db"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS trades(id INTEGER PRIMARY KEY, ts REAL, symbol TEXT, side TEXT, lots REAL,
            entry REAL, exit REAL, pnl REAL, mode TEXT);
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, ts REAL, actor TEXT, action TEXT, detail TEXT);
        CREATE TABLE IF NOT EXISTS secrets(name TEXT PRIMARY KEY, value BLOB);""")
        key = os.environ.get("HEZRON_SECRET_KEY")
        if not key: raise RuntimeError("Set HEZRON_SECRET_KEY (generate with: python -m hezron_fx.storage)")
        self.fernet = Fernet(key.encode())

    def audit(self, actor, action, detail=""):
        self.db.execute("INSERT INTO audit(ts,actor,action,detail) VALUES(?,?,?,?)", (time.time(), actor, action, json.dumps(detail, default=str)))
        self.db.commit()

    def add_trade(self, t):
        self.db.execute("INSERT INTO trades(ts,symbol,side,lots,entry,exit,pnl,mode) VALUES(?,?,?,?,?,?,?,?)",
                        (time.time(), t["symbol"], t["side"], t["lots"], t["entry"], t.get("exit"), t.get("pnl"), t.get("mode", "DEMO")))
        self.db.commit()

    def trades(self, limit=200):
        cur = self.db.execute("SELECT ts,symbol,side,lots,entry,exit,pnl,mode FROM trades ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(zip(("ts", "symbol", "side", "lots", "entry", "exit", "pnl", "mode"), r)) for r in cur]

    def audit_log(self, limit=100):
        cur = self.db.execute("SELECT ts,actor,action,detail FROM audit ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(zip(("ts", "actor", "action", "detail"), r)) for r in cur]

    def put_secret(self, name, value):
        self.db.execute("INSERT OR REPLACE INTO secrets VALUES(?,?)", (name, self.fernet.encrypt(value.encode()))); self.db.commit()

    def get_secret(self, name):
        r = self.db.execute("SELECT value FROM secrets WHERE name=?", (name,)).fetchone()
        return self.fernet.decrypt(r[0]).decode() if r else None

if __name__ == "__main__":
    print("HEZRON_SECRET_KEY=" + Fernet.generate_key().decode())

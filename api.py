"""FastAPI backend: auth, status, signals, pair toggles, confirm/kill, backtest, websocket feed.
Run: HEZRON_SECRET_KEY=... HEZRON_ADMIN_PASSWORD=... uvicorn hezron_fx.api:app"""
import os, secrets, time, hashlib, asyncio
from fastapi import FastAPI, HTTPException, Depends, Header, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from .config import Config, PAIRS
from .broker import PaperBroker
from .engine import Engine
from .storage import Store

app = FastAPI(title="HEZRON AI FOREX TRADER", version="0.1.0")
cfg = Config.load(); broker = PaperBroker(cfg.initial_balance, cfg.costs.commission_per_lot_usd)
store = Store(os.environ.get("HEZRON_DB", "hezron.db")); engine = Engine(cfg, broker, store)

SALT = os.environ.get("HEZRON_SALT", "hezron-salt").encode()
_pw = os.environ.get("HEZRON_ADMIN_PASSWORD")
if not _pw or len(_pw) < 10: raise RuntimeError("Set HEZRON_ADMIN_PASSWORD (min 10 chars)")
ADMIN_HASH = hashlib.pbkdf2_hmac("sha256", _pw.encode(), SALT, 200_000)
SESSIONS, ATTEMPTS, TTL = {}, {}, 1800

class Login(BaseModel): username: str; password: str
class Toggle(BaseModel): symbol: str; active: bool
class Mode(BaseModel): mode: str

def auth(authorization: str = Header(default="")):
    tok = authorization.removeprefix("Bearer ").strip(); s = SESSIONS.get(tok)
    if not s or s["exp"] < time.time(): raise HTTPException(401, "not authenticated")
    s["exp"] = time.time() + TTL; return s

@app.post("/api/login")
def login(b: Login):
    n = ATTEMPTS.get(b.username, (0, 0))
    if n[0] >= 5 and time.time() - n[1] < 300: raise HTTPException(429, "too many attempts, wait 5 minutes")
    h = hashlib.pbkdf2_hmac("sha256", b.password.encode(), SALT, 200_000)
    if b.username != "admin" or not secrets.compare_digest(h, ADMIN_HASH):
        ATTEMPTS[b.username] = (n[0] + 1, time.time()); store.audit(b.username, "login_failed"); raise HTTPException(401, "bad credentials")
    ATTEMPTS.pop(b.username, None); tok = secrets.token_urlsafe(32)
    SESSIONS[tok] = dict(user="admin", exp=time.time() + TTL); store.audit("admin", "login"); return dict(token=tok)

def snapshot():
    acc = broker.account(); hist = broker.history; day = time.time() - 86400
    wins = [t for t in hist if t["pnl"] > 0]
    return dict(account=acc, mode=cfg.mode, broker_mode=acc["mode"], suspended=engine.risk.suspended, suspend_reason=engine.risk.suspend_reason,
                drawdown_pct=round(engine.risk.drawdown_pct(acc["equity"]), 2), daily_loss_pct=round(engine.risk.daily_loss_pct(acc["equity"]), 2),
                daily_pnl=round(sum(t["pnl"] for t in hist if t["closed"] > day), 2),
                weekly_pnl=round(sum(t["pnl"] for t in hist if t["closed"] > time.time() - 7*86400), 2),
                monthly_pnl=round(sum(t["pnl"] for t in hist if t["closed"] > time.time() - 30*86400), 2),
                win_rate=round(len(wins) / len(hist), 3) if hist else None, closed=len(hist),
                open_trades=broker.open_positions(), signals=engine.last_signals, pending=engine.pending, active_pairs=cfg.active_pairs)

@app.get("/api/status")
def status(_=Depends(auth)): return snapshot()
@app.get("/api/trades")
def trades(_=Depends(auth)): return store.trades()
@app.get("/api/audit")
def audit(_=Depends(auth)): return store.audit_log()
@app.get("/api/pairs")
def pairs(_=Depends(auth)): return {p: p in cfg.active_pairs for p in PAIRS}

@app.post("/api/pairs")
def toggle(t: Toggle, s=Depends(auth)):
    if t.symbol not in PAIRS: raise HTTPException(400, "unknown symbol")
    if t.active and t.symbol not in cfg.active_pairs: cfg.active_pairs.append(t.symbol)
    if not t.active and t.symbol in cfg.active_pairs: cfg.active_pairs.remove(t.symbol)
    store.audit(s["user"], "pair_toggle", t.dict()); return {"active_pairs": cfg.active_pairs}

@app.post("/api/mode")
def set_mode(m: Mode, s=Depends(auth)):
    if m.mode not in ("manual", "auto"): raise HTTPException(400, "mode must be manual or auto")
    cfg.mode = m.mode; store.audit(s["user"], "mode", m.mode); return {"mode": cfg.mode}

@app.post("/api/confirm/{oid}")
def confirm(oid: str, s=Depends(auth)):
    if oid not in engine.pending: raise HTTPException(404, "no such pending order")
    return engine.confirm(oid, s["user"])

@app.post("/api/emergency-stop")
def kill(s=Depends(auth)): engine.emergency_stop(s["user"]); return {"stopped": True}

@app.post("/api/resume")
def resume(s=Depends(auth)):
    if engine.risk.emergency_stop: engine.risk.emergency_stop = False
    engine.risk.resume(); store.audit(s["user"], "resume"); return {"resumed": True}

@app.websocket("/ws")
async def ws(sock: WebSocket, token: str = ""):
    s = SESSIONS.get(token)
    if not s or s["exp"] < time.time(): await sock.close(code=4401); return
    await sock.accept()
    try:
        while True: await sock.send_json(snapshot()); await asyncio.sleep(2)
    except WebSocketDisconnect: pass

STATIC = os.path.join(os.path.dirname(__file__), "..", "static")
app.mount("/static", StaticFiles(directory=STATIC), name="static")
@app.get("/")
def index(): return FileResponse(os.path.join(STATIC, "index.html"))

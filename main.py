import asyncio, logging, os, re, secrets, time
from contextlib import asynccontextmanager
import bcrypt, jwt
from fastapi import FastAPI, Depends, HTTPException, Header, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from .db import Base, engine, Session, User, Match
from . import sim

SECRET = os.getenv("JWT_SECRET") or secrets.token_hex(32)
INTERVAL = float(os.getenv("SIM_INTERVAL", "2.5"))
running = True

def make_user(email, password, name, role="fan"):
    with Session() as s:
        u = User(email=email.lower(), name=name, role=role,
                 password=bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode())
        s.add(u); s.commit()
        return u

async def loop():
    while True:
        await asyncio.sleep(INTERVAL)
        if running:
            try: sim.tick()
            except Exception: logging.exception("simulator tick failed")

@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    with Session() as s:
        if not s.get(Match, "demo"):
            s.add(Match(id="demo", team_a="Coastal Kings", team_b="Delta Strikers")); s.commit()
    if os.getenv("SEED_DEMO") == "1":  # development only
        for role in ("admin", "fan"):
            try: make_user(f"{role}@demo.test", f"{role}-dev-only", role.title(), role)
            except IntegrityError: pass
    task = asyncio.create_task(loop())
    yield
    task.cancel()

app = FastAPI(title="Krikbuzz Live", lifespan=lifespan)

class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=72)

class Signup(Login):
    name: str = Field(min_length=1, max_length=60)

def session_for(u):
    token = jwt.encode({"sub": str(u.id), "exp": int(time.time()) + 86400}, SECRET, "HS256")
    return {"token": token, "user": {"id": str(u.id), "name": u.name, "email": u.email, "role": u.role}}

def current_user(authorization: str = Header("")):
    try:
        uid = jwt.decode(authorization.removeprefix("Bearer "), SECRET, ["HS256"])["sub"]
    except jwt.PyJWTError:
        raise HTTPException(401, "Please log in")
    with Session() as s:
        u = s.get(User, int(uid))
    if not u: raise HTTPException(401, "Please log in")
    return u

def admin(u=Depends(current_user)):
    if u.role != "admin": raise HTTPException(403, "Admins only")
    return u

def need_match(match_id):
    with Session() as s:
        m = s.get(Match, match_id)
    if not m: raise HTTPException(404, "Match not found")
    return m

@app.get("/api/health")
def health(): return {"status": "ok"}

@app.post("/api/auth/signup")
def signup(b: Signup):
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", b.email) or len(b.password.encode()) > 72:
        raise HTTPException(422, "Invalid email or password")
    try: return session_for(make_user(b.email, b.password, b.name))
    except IntegrityError: raise HTTPException(409, "Email already registered")

@app.post("/api/auth/login")
def login(b: Login):
    with Session() as s:
        u = s.scalars(select(User).where(User.email == b.email.lower())).first()
    if not u or len(b.password.encode()) > 72 or not bcrypt.checkpw(b.password.encode(), u.password.encode()):
        raise HTTPException(401, "Wrong email or password")
    return session_for(u)

@app.get("/api/matches")
def matches():
    with Session() as s:
        rows = s.scalars(select(Match)).all()
    out = []
    for m in rows:
        innings, _, balls = sim.position(m.id)
        out.append({"id": m.id, "teamA": m.team_a, "teamB": m.team_b, "status": m.status,
                    "innings": innings, "score": sim.score(balls)})
    return {"matches": out}

@app.get("/api/matches/{match_id}/balls")
def balls(match_id: str, since: int = 0):
    need_match(match_id)
    return {"balls": sim.balls_since(match_id, since)}

@app.post("/api/matches/{match_id}/simulate")
async def simulate(match_id: str, action: str = "start", u=Depends(admin)):
    global running
    need_match(match_id)
    if match_id != "demo" or action not in ("start", "stop", "step"):
        raise HTTPException(422, "Only demo: start, stop or step")
    if action == "step": return {"ball": sim.tick()}
    running = action == "start"
    return {"running": running}

@app.websocket("/ws")
async def ws(sock: WebSocket, matchId: str, since: int = 0):
    await sock.accept()
    q = asyncio.Queue(maxsize=200)
    subs = sim.subscribers.setdefault(matchId, set())
    subs.add(q)  # subscribe BEFORE replay so nothing falls in the gap
    try:
        last = since
        for m in sim.balls_since(matchId, since):
            await sock.send_json(m); last = m["seq"]
        while (m := await q.get()) is not None:
            if m["seq"] > last:  # skip what replay already sent
                await sock.send_json(m); last = m["seq"]
        await sock.close(1013)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        subs.discard(q)

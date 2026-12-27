"""Cricket rules and the demo simulator. Single writer: run ONE server process."""
import asyncio, random
from sqlalchemy import select
from .db import Session, Ball

subscribers: dict[str, set[asyncio.Queue]] = {}

def wire(b):
    return {"type": "ball", "matchId": b.match_id, "seq": b.seq, "innings": b.innings,
            **b.data, "timestamp": b.created.isoformat()}

def balls_since(match_id, since):
    with Session() as s:
        q = select(Ball).where(Ball.match_id == match_id, Ball.seq > since).order_by(Ball.seq)
        return [wire(b) for b in s.scalars(q)]

def score(balls):
    runs = sum(b["runs"] for b in balls)
    legal = sum(b["legal"] for b in balls)
    return {"runs": runs, "wickets": sum(b["wicket"] for b in balls),
            "overs": f"{legal // 6}.{legal % 6}", "legalBalls": legal,
            "runRate": round(runs * 6 / legal, 2) if legal else 0.0}

def batting(balls):
    """Return (striker, non_striker) batter numbers after these balls."""
    striker, other, nxt, legal = 1, 2, 3, 0
    for b in balls:
        if b["wicket"]:
            striker, nxt = nxt, nxt + 1
        elif b["batRuns"] % 2:
            striker, other = other, striker
        legal += b["legal"]
        if b["legal"] and legal % 6 == 0:
            striker, other = other, striker
    return striker, other

def position(match_id):
    """Innings and its balls for the NEXT delivery, rebuilt from the database."""
    with Session() as s:
        q = select(Ball).where(Ball.match_id == match_id).order_by(Ball.seq.desc())
        last = s.scalars(q.limit(1)).first()
        if not last:
            return 1, 0, []
        balls = [wire(b) for b in s.scalars(q.where(Ball.innings == last.innings))][::-1]
        st = score(balls)
        done = st["legalBalls"] >= 120 or st["wickets"] >= 10
        if last.innings % 2 == 0:  # chase finished?
            first = [wire(b) for b in s.scalars(q.where(Ball.innings == last.innings - 1))]
            done = done or st["runs"] > score(first)["runs"]
        return (last.innings + 1, last.seq, []) if done else (last.innings, last.seq, balls)

def tick(match_id="demo", rng=random):
    innings, seq, balls = position(match_id)
    kind = rng.choices([0, 1, 2, 4, 6, "W", "wd", "nb"], [32, 34, 10, 11, 5, 5, 2, 1])[0]
    extra = 1 if kind in ("wd", "nb") else 0
    bat = kind if isinstance(kind, int) else 0
    legal_count = score(balls)["legalBalls"]
    striker, other = batting(balls)
    side = "A" if innings % 2 else "B"
    bowl = "B" if side == "A" else "A"
    data = {"over": legal_count // 6 + 1, "ball": legal_count % 6 + 1,
            "runs": bat + extra, "batRuns": bat, "extras": extra,
            "extraType": kind if extra else None, "wicket": kind == "W",
            "legal": not extra, "batter": f"{side} Batter {striker}",
            "nonStriker": f"{side} Batter {other}",
            "bowler": f"{bowl} Bowler {legal_count // 6 % 5 + 1}", "commentary": None}
    with Session() as s:
        b = Ball(match_id=match_id, seq=seq + 1, innings=innings, data=data)
        s.add(b); s.commit()
        msg = wire(b)
    for q in list(subscribers.get(match_id, ())):
        if q.full():  # slow client: drop it, it reconnects with ?since=
            subscribers[match_id].discard(q)
            q.get_nowait(); q.put_nowait(None)
        else:
            q.put_nowait(msg)
    return msg

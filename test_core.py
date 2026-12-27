import os, tempfile
os.environ.update(DATABASE_URL=f"sqlite:///{tempfile.mkdtemp()}/t.db", SIM_INTERVAL="0.05", SEED_DEMO="1")
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app import sim

def ball(runs=0, bat=0, legal=True, wicket=False):
    return dict(runs=runs, batRuns=bat, legal=legal, wicket=wicket)

def test_score_and_strike():
    balls = [ball(1, 1), ball(1, 0, False), ball(wicket=True)]
    assert sim.score(balls) == dict(runs=2, wickets=1, overs="0.2", legalBalls=2, runRate=6.0)
    assert sim.batting(balls) == (3, 1)

def test_auth_roles_and_replay():
    with TestClient(app) as c:
        def token(path, **body):
            return {"Authorization": "Bearer " + c.post(path, json=body).json()["token"]}
        fan = token("/api/auth/signup", email="a@b.com", password="password123", name="A")
        boss = token("/api/auth/login", email="admin@demo.test", password="admin-dev-only")
        url = "/api/matches/demo/simulate"
        assert c.post(url).status_code == 401
        assert c.post(url, headers=fan).status_code == 403
        assert c.post(url + "?action=step", headers=boss).status_code == 200
        with c.websocket_connect("/ws?matchId=demo&since=0") as w:
            first = [w.receive_json()["seq"] for _ in range(3)]
        with c.websocket_connect(f"/ws?matchId=demo&since={first[-1]}") as w:
            rest = [w.receive_json()["seq"] for _ in range(5)]
        assert first + rest == list(range(1, 9))

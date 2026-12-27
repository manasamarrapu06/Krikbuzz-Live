# Krikbuzz Live (phase 1: backend core)
    pip install -r requirements.txt
    createdb krikbuzz
    cp .env.example .env   # edit, then:
    set -a; . ./.env; set +a
    uvicorn backend.app.main:app --workers 1
    python -m pytest
API docs: /docs. Without DATABASE_URL it uses SQLite (development only).
Dev accounts (SEED_DEMO=1 only, never in production): admin@demo.test / admin-dev-only, fan@demo.test / fan-dev-only.
Simulator: starts automatically; admin POST /api/matches/demo/simulate?action=start|stop|step.
Innings numbers keep rising so the demo never ends (odd: team A bats, even: team B).
Reconnect: the socket subscribes, replays seq > since from the database, then streams, skipping duplicates.
Scaling: in-process fan-out, so one worker only. Redis pub/sub and a separate simulator process are needed for more.

# ResolveDesk 1.1 — modular MVP

Local IT support prototype. The frontend is vanilla JavaScript and the backend is FastAPI with SQLite.
Same ticket API, visual design and database schema as v1.0. No authentication yet; keep it local.

## Upgrade an existing installation (Git Bash)
1. Stop Uvicorn with Ctrl+C. From the existing project root, back up the database using:
   `python -c "import sqlite3; a=sqlite3.connect('resolvedesk.db'); b=sqlite3.connect('../resolvedesk-backup.db'); a.backup(b); b.close(); a.close()"`
   Confirm the original database exists before running the command.
2. Extract this archive to a separate location. Copy `backend/`, `frontend/`, `tests/`, `pytest.ini` and optionally `README.md` into the existing project root. Keep your `.venv`, `.git`, `.gitignore`, `requirements.txt` and `resolvedesk.db`.
3. Start with `source .venv/Scripts/activate` then `python -m uvicorn backend.app.main:app --reload --port 8002`.
4. Open http://127.0.0.1:8002 and confirm your existing tickets and their statuses. Run `python -m pytest -v` in another activated terminal. The tests use temporary databases.
5. Once confirmed, delete only the legacy root `main.py`, `test_app.py`, and `static/` from the existing project. Commit the refactor on your current development branch.

## Fresh installation (Git Bash on Windows)
```bash
python -m venv .venv
source .venv/Scripts/activate
python -m pip install -r requirements.txt
python -m uvicorn backend.app.main:app --reload --port 8002
```
SQLite is created automatically at the project root. `RESOLVEDESK_DB` may override the path.
API docs: http://127.0.0.1:8002/docs. Health: http://127.0.0.1:8002/health.

## Tests
```bash
python -m pip install pytest httpx
python -m pytest -v
```

## Architecture
`backend/app/main.py` wires routes and static frontend; `core/config.py` holds paths; `database/connection.py` manages SQLite; `schemas/ticket.py` validates data; `routes/` handles HTTP; `services/` handles ticket logic. `frontend/assets/js/api.js` handles fetch; `utils.js` contains common UI helpers; `app.js` handles rendering and events. `tests/` contains lifecycle and legacy database regression tests.

## Limits
No authentication, authorization or organization isolation. Do not expose publicly. No database or virtual environment is shipped. This is a refactor, not the authentication sprint.

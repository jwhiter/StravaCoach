# StravaCoach App

Intelligent running performance analysis and AI training platform integrated with Strava.

## Architecture

```
app/
├── api/          # HTTP route handlers and auth dependencies
├── core/         # Configuration, database, security
├── models/       # SQLAlchemy ORM models
├── schemas/      # Pydantic request/response schemas
├── services/     # Business logic & external integrations
└── ai/           # LLM orchestration, prompts & coaching
alembic/          # Database migrations
tests/            # Automated pytest suite
```

## Features
- Strava OAuth2 sync & `activities.csv` bulk import (`/api/v1/activities/import`)
- Deterministic performance analysis, periodized training plans, workout matching & AI coaching

## Local Development

1. Create a virtual environment and install dependencies:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
   ```
2. Copy `.env.example` to `.env` and configure secrets.
3. Run database migrations:
   ```powershell
   .\.venv\Scripts\alembic.exe upgrade head
   ```
4. Start the API server:
   ```powershell
   .\.venv\Scripts\uvicorn.exe app.main:app --reload
   ```
5. Run tests:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -v
   ```

## Production Deployment (Docker + PostgreSQL)

1. Copy `.env.example` to `.env` and set a strong `SECRET_KEY`, `STRAVA_CLIENT_ID`, `STRAVA_CLIENT_SECRET`, and `LLM_API_KEY`.
2. Start the stack:
   ```bash
   docker compose up --build -d
   ```
3. Verify health & readiness:
   - `GET /health`
   - `GET /ready`

### Database Backup & Recovery (PostgreSQL)
- **Backup**:
  ```bash
  docker compose exec db pg_dump -U stravacoach stravacoach > backup.sql
  ```
- **Restore**:
  ```bash
  cat backup.sql | docker compose exec -T db psql -U stravacoach stravacoach
  ```

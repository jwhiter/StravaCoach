# StravaCoach Roadmap

## Phase 1: Core Architecture, Database & Auth Foundation (Implemented — Tests Unverified)
- [x] Modular FastAPI structure (`core`, `models`, `schemas`, `api`, `services`, `ai`)
- [x] Environment-based configuration (`pydantic-settings`) with SQLite/PostgreSQL support
- [x] SQLAlchemy models for `User` and `AthleteProfile`
- [x] Alembic migration setup
- [x] JWT authentication (`/api/v1/auth/register`, `/login`, `/me`) and `/health`, `/ready`
- [ ] Automated test verification (unverified in current environment)

## Phase 2: Athlete Profile & Race Management (Implemented — Tests Unverified)
- [x] Athlete profile CRUD endpoints (`/api/v1/athlete/profile`)
- [x] Target race CRUD endpoints (`/api/v1/races`) with preparation-period & realism assessment

## Phase 3: Strava OAuth & Activity Synchronization (Implemented — Tests Unverified)
- [x] Strava OAuth2 flow & persistent token storage
- [x] Historical & incremental Strava activity sync

## Phase 4: Performance Analysis Engine (Implemented — Tests Unverified)
- [x] Deterministic metrics service (volume, consistency, long-run progression, pace/HR distribution, threshold pace, race predictions) with confidence indicators

## Phase 5: Training Plan Generation & Validation (Implemented — Tests Unverified)
- [x] Periodized training plan generator
- [x] Deterministic plan validation rules

## Phase 6: AI Coaching & Plan Adaptation (Implemented — Tests Unverified)
- [x] Configurable LLM provider & versioned prompts
- [x] Conversational AI coach & workout matching / adaptive coaching

## Phase 8: Stabilization, Security & Production Readiness (Implemented — CI Pending Execution)
- [x] Security audit (XSS escaping, configurable CORS, user-level isolation)
- [x] Dedicated `migrate` container to prevent concurrent replica migrations
- [x] GitHub Actions CI workflow (`.github/workflows/ci.yml`)
- [x] Backup & recovery documentation
- [x] Strava `activities.csv` import (`/api/v1/activities/import` + Settings UI)

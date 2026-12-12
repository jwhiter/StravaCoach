import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1.activities import router as activities_router
from app.api.v1.athlete import router as athlete_router
from app.api.v1.auth import router as auth_router
from app.api.v1.coach import router as coach_router
from app.api.v1.health import router as health_router
from app.api.v1.performance import router as performance_router
from app.api.v1.races import router as races_router
from app.api.v1.strava import router as strava_router
from app.api.v1.training_plans import router as training_plans_router
from app.core.config import get_settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    debug=settings.debug,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.debug else settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def serve_frontend() -> FileResponse:
    """Serve the StravaCoach single-page frontend."""
    return FileResponse(str(STATIC_DIR / "index.html"))

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(athlete_router)
app.include_router(races_router)
app.include_router(strava_router)
app.include_router(activities_router)
app.include_router(performance_router)
app.include_router(training_plans_router)
app.include_router(coach_router)

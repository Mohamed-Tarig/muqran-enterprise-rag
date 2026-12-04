import logging

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.storage.postgres import check_postgres
from app.storage.qdrant import check_qdrant

logger = logging.getLogger(__name__)


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    debug=settings.debug,
)


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/ready")
def readiness_check():
    checks = {}

    for name, check in {
        "postgres": check_postgres,
        "qdrant": check_qdrant,
    }.items():
        try:
            checks[name] = check()
        except Exception:
            logger.exception("Readiness check failed: %s", name)
            checks[name] = False

    ready = all(checks.values())

    return JSONResponse(
        status_code=200 if ready else 503,
        content={
            "status": "ready" if ready else "not_ready",
            "checks": checks,
        },
    )

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.api.body_limit import BodySizeLimit
from app.api.routes import router
from app.api.services import ApiServices
from app.core.config import settings
from app.observability import REQUESTS, configure_logging, request_id_var
from app.storage.postgres import check_postgres
from app.storage.qdrant import check_qdrant

logger = logging.getLogger(__name__)


def create_app(services: ApiServices | None = None) -> FastAPI:
    """``services`` is injected by tests; otherwise it is built at startup
    (model clients, index, signing key)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if getattr(app.state, "services", None) is None:
            from app.api.services import build_services

            configure_logging()
            app.state.services = build_services()
        yield

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        debug=settings.debug,
        lifespan=lifespan,
    )
    app.state.services = services
    app.include_router(router)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        # Generated server-side: a caller-supplied ID could collide with
        # another user's audit record.
        request_id = uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 500
        try:
            try:
                response = await call_next(request)
            except Exception as exc:  # noqa: BLE001 - last resort, still traceable
                # Type only: exception text can carry request data.
                logger.error(
                    "unhandled error", extra={"fields": {"error": type(exc).__name__}}
                )
                response = JSONResponse({"detail": "Internal error"}, status_code=500)
            status = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            route = request.scope.get("route")
            REQUESTS.labels(getattr(route, "path", "unmatched"), str(status)).inc()
            logger.debug(
                "request",
                extra={
                    "fields": {
                        "method": request.method,
                        "status": status,
                        "ms": round((time.perf_counter() - started) * 1000, 1),
                    }
                },
            )
            request_id_var.reset(token)

    # Added last, so it runs first: oversized bodies are refused before
    # anything reads them.
    app.add_middleware(BodySizeLimit, max_bytes=settings.max_request_bytes)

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

        details = {}
        services = getattr(app.state, "services", None)
        if getattr(services, "index_check", None) is not None:
            try:
                status = services.index_check()
                checks["index"] = status.ready
                if not status.ready:
                    details["index"] = {
                        "reason": status.reason,
                        "missing_versions": status.missing_versions,
                    }
            except Exception:
                logger.exception("Readiness check failed: index")
                checks["index"] = False

        ready = all(checks.values())

        return JSONResponse(
            status_code=200 if ready else 503,
            content={
                "status": "ready" if ready else "not_ready",
                "checks": checks,
                **({"details": details} if details else {}),
            },
        )

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        # Scraped from inside the network; not exposed through the gateway.
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app


app = create_app()

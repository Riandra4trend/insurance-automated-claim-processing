"""FastAPI application."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.config import get_settings
from app.db import create_schema, session_scope
from app.logging_setup import configure_logging
from app.services.errors import DomainError

log = logging.getLogger(__name__)
_bootstrapped = False


def bootstrap() -> None:
    """Validate configuration, create schema (dev), seed reference data. Safe to call more than once."""
    global _bootstrapped
    if _bootstrapped:
        return
    s = get_settings()
    if s.is_production:
        problems = s.production_problems()
        if problems:
            raise RuntimeError("refusing to start in production:\n - " + "\n - ".join(problems))
    else:
        from app.llm.privacy import route_violations

        for problem in route_violations(s):
            log.warning("privacy gate: %s (allowed only for synthetic / de-identified claims outside production)", problem)
    if s.auto_create_schema:
        create_schema()
    if s.seed_on_startup:
        from app.seed import seed_all, seed_reference_data

        with session_scope() as db:
            (seed_reference_data if s.is_production else seed_all)(db)
    _bootstrapped = True


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    configure_logging(s.log_level)
    bootstrap()
    worker = None
    if s.embedded_worker:
        from app.pipeline.worker import Worker

        worker = Worker()
        worker.start()
    yield
    if worker is not None:
        worker.stop()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="Claim Triage API", version=__version__, lifespan=lifespan,
                  docs_url=f"{s.api_prefix}/docs", openapi_url=f"{s.api_prefix}/openapi.json")
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, exc: DomainError):
        return JSONResponse(status_code=exc.status_code, content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}})

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        errors = [{"loc": list(e.get("loc", [])), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
        return JSONResponse(status_code=422, content={"error": {"code": "VALIDATION_ERROR", "message": {"en": "Invalid request", "id": "Permintaan tidak valid"},
                                                                "details": {"errors": errors}}})

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        return response

    from app.api import routes_admin, routes_auth, routes_claims, routes_review

    for module in (routes_auth, routes_claims, routes_review, routes_admin):
        app.include_router(module.router, prefix=s.api_prefix)
    return app


app = create_app()

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from cryptography.fernet import InvalidToken
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from app.actual import Actual
from app.api import DB, internal, router
from app.config import Settings
from app.consorsbank import Consorsbank
from app.contracts import UpstreamError
from app.sync import RequestError, Services

logging.getLogger("fints").setLevel(logging.WARNING)


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()  # type: ignore[call-arg]
    engine = create_engine(
        config.sqlalchemy_url,
        pool_pre_ping=True,
        pool_timeout=3,
        connect_args={"connect_timeout": 3},
        hide_parameters=True,
    )
    alembic = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    alembic.attributes["settings"] = config
    revisions = set(ScriptDirectory.from_config(alembic).get_heads())

    @asynccontextmanager
    async def lifespan(instance: FastAPI) -> AsyncIterator[None]:
        try:
            # Check the key before touching an existing database.
            config.cipher
            await run_in_threadpool(command.upgrade, alembic, "head")
            with httpx.Client(
                base_url=f"{config.actual_api_url.rstrip('/')}/v1/",
                headers={"X-API-Key": config.actual_api_key.get_secret_value()},
                timeout=30.0,
            ) as client:
                instance.state.engine = engine
                instance.state.services = Services(
                    config,
                    Consorsbank(config.fints_product_id, config.fints_product_version),
                    Actual(client),
                )
                yield
        finally:
            engine.dispose()

    app = FastAPI(title="Consorsbank Sync", lifespan=lifespan)
    app.include_router(router)
    app.include_router(internal)

    @app.exception_handler(RequestError)
    async def request_error(_req: Request, exc: RequestError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"detail": str(exc)})

    @app.exception_handler(UpstreamError)
    async def upstream_error(_req: Request, exc: UpstreamError) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    @app.exception_handler(InvalidToken)
    async def invalid_token(_req: Request, _exc: InvalidToken) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={"detail": "A stored credential could not be decrypted."},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(
        _req: Request, exc: RequestValidationError
    ) -> JSONResponse:
        detail = "Check the submitted fields."
        issues = [validation_issue(issue) for issue in exc.errors()]
        return JSONResponse(
            status_code=422, content={"detail": detail, "issues": issues}
        )

    @app.get("/health/live")
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready")
    def ready(db: DB) -> JSONResponse:
        try:
            db.execute(text("SET LOCAL statement_timeout = 1500"))
            version = set(
                db.execute(text("SELECT version_num FROM alembic_version")).scalars()
            )
            if version == revisions:
                return JSONResponse({"status": "ready"})
        except SQLAlchemyError:
            pass
        return JSONResponse({"status": "unavailable"}, status_code=503)

    return app


def validation_issue(issue: dict[str, Any]) -> dict[str, str]:
    # Validation inputs can contain bank and budget credentials.
    message = (
        str(issue["msg"]) if issue["type"] == "value_error" else "Enter a valid value."
    )
    location = ".".join(str(part) for part in issue["loc"][1:])
    return {"field": location, "message": message}

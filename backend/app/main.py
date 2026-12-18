"""FastAPI application entrypoint and route registration."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.app.config import Settings, get_settings
from backend.app.db import create_db_engine, create_session_factory, get_db
from backend.app.ingestion import BatchConflictError
from backend.app.investigation.service import InvestigationNotFoundError
from backend.app.investigation.validator import InvestigationValidationError
from backend.app.queries import TestNotFoundError
from backend.app.routes_batches import router as batches_router
from backend.app.routes_investigations import router as investigations_router
from backend.app.routes_tests import router as tests_router


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build and configure the FastAPI application instance."""
    resolved_settings = settings or get_settings()
    engine = create_db_engine(resolved_settings.database_url)
    session_factory = create_session_factory(engine)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(
        title="AI Flaky Test Investigator",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.engine = engine
    app.state.session_factory = session_factory

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved_settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(BatchConflictError)
    def handle_batch_conflict(
        _request: Request, exc: BatchConflictError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={
                "error": {
                    "code": "BATCH_CONFLICT",
                    "message": str(exc),
                    "details": [],
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = exc.errors()
        is_invalid_json = any(err.get("type") == "json_invalid" for err in errors)
        status_code = (
            status.HTTP_400_BAD_REQUEST
            if is_invalid_json
            else status.HTTP_422_UNPROCESSABLE_CONTENT
        )
        error_code = "INVALID_JSON" if is_invalid_json else "VALIDATION_ERROR"
        message = (
            "Request body is not valid JSON."
            if is_invalid_json
            else (errors[0].get("msg", "Request validation failed.") if errors else "Request validation failed.")
        )
        return JSONResponse(
            status_code=status_code,
            content={
                "error": {
                    "code": error_code,
                    "message": message,
                    "details": jsonable_encoder(
                        errors,
                        custom_encoder={Exception: str},
                    ),
                }
            },
        )

    @app.exception_handler(TestNotFoundError)
    def handle_test_not_found(
        _request: Request, exc: TestNotFoundError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={
                "error": {
                    "code": "TEST_NOT_FOUND",
                    "message": str(exc),
                    "details": [],
                }
            },
        )

    @app.exception_handler(InvestigationNotFoundError)
    def handle_investigation_not_found(
        _request: Request, exc: InvestigationNotFoundError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={
                "error": {
                    "code": "INVESTIGATION_NOT_FOUND",
                    "message": str(exc),
                    "details": [],
                }
            },
        )

    @app.exception_handler(InvestigationValidationError)
    def handle_investigation_validation_error(
        _request: Request, exc: InvestigationValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={
                "error": {
                    "code": "INVALID_INVESTIGATION_REPORT",
                    "message": str(exc),
                    "details": [],
                }
            },
        )

    app.include_router(batches_router)
    app.include_router(tests_router)
    app.include_router(investigations_router)

    @app.get("/api/v1/health")
    def health_check(db: Session = Depends(get_db)) -> dict[str, str]:
        """Verify the API and database connection are ready."""
        db.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "service": "flaky-test-investigator",
            "schema_version": "1",
        }

    return app


app = create_app()


import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from logging import getLogger

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from app.auth.routes import router as auth_router
from app.auth.tokens import signing_key
from app.bookings import router as bookings_router
from app.database import database_url, register_sqlite_functions
from app.events import public_router, router as events_router
from app.posters import router as posters_router

logger = getLogger(__name__)


def create_app() -> FastAPI:
    jwt_secret = signing_key()
    engine = create_engine(database_url())
    event.listen(engine, "connect", register_sqlite_functions)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="Event Ticket Booking API", lifespan=lifespan)
    origins = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin.strip() for origin in origins.split(",") if origin.strip()],
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.state.jwt_secret = jwt_secret
    app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    app.include_router(auth_router)
    app.include_router(events_router)
    app.include_router(public_router)
    app.include_router(posters_router)
    app.include_router(bookings_router)

    @app.exception_handler(OperationalError)
    async def database_error(_: Request, error: OperationalError) -> JSONResponse:
        logger.warning("Database operation failed: %s", type(error.orig).__name__)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "Database is temporarily unavailable."},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, error: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "detail": [
                    {"loc": issue["loc"], "msg": issue["msg"], "type": issue["type"]}
                    for issue in error.errors()
                ],
            },
        )

    return app


app = create_app()

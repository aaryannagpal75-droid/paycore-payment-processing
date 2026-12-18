import os

from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes.payments import build_payments_router
from app.api.routes.operations import build_operations_router
from app.api.routes.demo import build_demo_router
from app.infrastructure.database import Base, build_database
from app.infrastructure import models  # noqa: F401 - register SQLAlchemy models
from app.infrastructure.ledger_seed import seed_ledger_accounts
from app.infrastructure.payment_repository import SqlPaymentRepository
from app.modules.payment_processing.orchestrator import PaymentOrchestrator
from app.modules.providers.simulated import SimulatedPaymentProvider
from app.security.api_keys import load_api_key_registry


def create_app(
    database_url: str | None = None,
    *,
    auto_create_schema: bool = False,
    api_key_registry: dict[str, str] | None = None,
) -> FastAPI:
    url = database_url or os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://paycore:paycore@localhost:5432/paycore",
    )
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    engine, sessions = build_database(url)
    repository = SqlPaymentRepository(sessions)
    provider = SimulatedPaymentProvider()
    payment_processing = PaymentOrchestrator(repository, provider)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if auto_create_schema:
            # Convenience for isolated tests and local experiments only.
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            await seed_ledger_accounts(sessions)
        yield
        await engine.dispose()

    app = FastAPI(
        title="PayCore",
        description="Simulated, provider-independent payment processing.",
        version="0.6.0",
        lifespan=lifespan,
    )
    app.state.api_key_registry = (
        api_key_registry if api_key_registry is not None else load_api_key_registry()
    )
    allowed_origins = [
        origin.strip()
        for origin in os.getenv("CORS_ORIGINS", "*").split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins or ["*"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Idempotency-Key", "Authorization"],
    )
    app.state.payment_processing = payment_processing
    app.include_router(build_payments_router(payment_processing))
    app.include_router(build_operations_router(payment_processing))
    app.include_router(build_demo_router(payment_processing))

    @app.get("/health", tags=["health"])
    async def health():
        try:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except Exception:
            from fastapi import HTTPException

            raise HTTPException(
                status_code=503,
                detail={"status": "unhealthy", "database": "unavailable"},
            )
        return {
            "status": "healthy",
            "application": "PayCore",
            "version": "0.6.0",
            "database": "connected",
        }

    return app

app = create_app()

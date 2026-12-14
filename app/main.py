import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes.payments import build_payments_router
from app.infrastructure.database import Base, build_database
from app.infrastructure import models  # noqa: F401 - register SQLAlchemy models
from app.infrastructure.ledger_seed import seed_ledger_accounts
from app.infrastructure.payment_repository import SqlPaymentRepository
from app.modules.payment_processing.orchestrator import PaymentOrchestrator
from app.modules.providers.simulated import SimulatedPaymentProvider


def create_app(
    database_url: str | None = None,
    *,
    auto_create_schema: bool = False,
) -> FastAPI:
    url = database_url or os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://paycore:paycore@localhost:5432/paycore",
    )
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
        version="0.3.0",
        lifespan=lifespan,
    )
    app.state.payment_processing = payment_processing
    app.include_router(build_payments_router(payment_processing))

    @app.get("/health", tags=["health"])
    async def health():
        return {"status": "healthy", "application": "PayCore", "version": "0.3.0"}

    return app


app = create_app()

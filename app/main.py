from fastapi import FastAPI

from app.api.routes.payments import build_payments_router
from app.modules.payment_processing.orchestrator import (
    InMemoryPaymentRepository,
    PaymentOrchestrator,
)
from app.modules.providers.simulated import SimulatedPaymentProvider

repository = InMemoryPaymentRepository()
provider = SimulatedPaymentProvider()
payment_processing = PaymentOrchestrator(repository, provider)

app = FastAPI(
    title="PayCore",
    description="Simulated, provider-independent payment processing.",
    version="0.1.0",
)

app.include_router(build_payments_router(payment_processing))


@app.get("/health", tags=["health"])
async def health():
    return {"status": "healthy", "application": "PayCore"}

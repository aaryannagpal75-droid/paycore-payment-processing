from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from app.domain.payments import Payment
from app.modules.payment_processing.orchestrator import (
    IdempotencyConflict,
    PaymentOrchestrator,
)

router = APIRouter(prefix="/payments", tags=["payments"])


class CreatePaymentRequest(BaseModel):
    merchant_id: str = Field(min_length=1, max_length=100)
    amount_minor: int = Field(gt=0)
    currency: str = Field(min_length=3, max_length=3)
    payment_method: str = Field(pattern="^simulated_card$")
    idempotency_key: str = Field(min_length=1, max_length=255)


class PaymentResponse(BaseModel):
    payment_id: UUID
    merchant_id: str
    amount_minor: int
    currency: str
    status: str
    provider: str | None
    provider_reference: str | None
    created_at: datetime

    @classmethod
    def from_domain(cls, payment: Payment) -> "PaymentResponse":
        return cls(
            payment_id=payment.id,
            merchant_id=payment.merchant_id,
            amount_minor=payment.amount_minor,
            currency=payment.currency,
            status=payment.status.value,
            provider=payment.provider_name,
            provider_reference=payment.provider_reference,
            created_at=payment.created_at,
        )


def build_payments_router(
    orchestrator: PaymentOrchestrator,
) -> APIRouter:
    routes = APIRouter(prefix="/payments", tags=["payments"])

    @routes.post("", response_model=PaymentResponse, status_code=201)
    async def create_payment(
        request: CreatePaymentRequest,
        idempotency_header: str | None = Header(
            default=None, alias="Idempotency-Key"
        ),
    ):
        key = idempotency_header or request.idempotency_key
        try:
            payment = await orchestrator.create_payment(
                merchant_id=request.merchant_id,
                amount_minor=request.amount_minor,
                currency=request.currency,
                payment_method=request.payment_method,
                idempotency_key=key,
            )
        except IdempotencyConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        return PaymentResponse.from_domain(payment)

    @routes.get("/{payment_id}", response_model=PaymentResponse)
    async def get_payment(payment_id: UUID):
        payment = await orchestrator.get_payment(payment_id)
        if payment is None:
            raise HTTPException(status_code=404, detail="Payment not found")
        return PaymentResponse.from_domain(payment)

    return routes

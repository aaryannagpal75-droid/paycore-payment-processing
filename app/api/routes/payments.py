from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from app.domain.payments import IdempotencyConflict, InvalidPaymentTransition, Payment
from app.modules.payment_processing import PaymentProcessing
from app.modules.payment_processing.errors import (
    PaymentNotFound,
    ProviderOutcomeUnknown,
)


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
    capture_reference: str | None
    captured_amount_minor: int | None
    created_at: datetime
    captured_at: datetime | None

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
            capture_reference=payment.capture_reference,
            captured_amount_minor=payment.captured_amount_minor,
            created_at=payment.created_at,
            captured_at=payment.captured_at,
        )


def build_payments_router(orchestrator: PaymentProcessing) -> APIRouter:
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
        except ProviderOutcomeUnknown as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        return PaymentResponse.from_domain(payment)

    @routes.get("/{payment_id}", response_model=PaymentResponse)
    async def get_payment(payment_id: UUID):
        payment = await orchestrator.get_payment(payment_id)
        if payment is None:
            raise HTTPException(status_code=404, detail="Payment not found")
        return PaymentResponse.from_domain(payment)

    @routes.post("/{payment_id}/capture", response_model=PaymentResponse)
    async def capture_payment(payment_id: UUID):
        try:
            payment = await orchestrator.capture_payment(payment_id)
        except PaymentNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except InvalidPaymentTransition as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ProviderOutcomeUnknown as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        return PaymentResponse.from_domain(payment)

    return routes

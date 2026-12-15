from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from app.domain.ledger import LedgerTransaction
from app.domain.payments import (
    IdempotencyConflict,
    InvalidPaymentTransition,
    Payment,
    PaymentStatus,
)
from app.modules.payment_processing import PaymentProcessing
from app.security.api_keys import MerchantPrincipal, require_merchant
from app.modules.payment_processing.errors import (
    PaymentNotFound,
    ProviderOutcomeUnknown,
)


class CreatePaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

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


class PaymentPageResponse(BaseModel):
    items: list[PaymentResponse]
    total: int
    limit: int
    offset: int


class LedgerPostingResponse(BaseModel):
    account_code: str
    account_name: str
    account_type: str
    direction: str
    amount_minor: int


class LedgerTransactionResponse(BaseModel):
    ledger_transaction_id: UUID
    reference_type: str
    reference_id: UUID
    currency: str
    description: str
    debit_total_minor: int
    credit_total_minor: int
    is_balanced: bool
    created_at: datetime
    postings: list[LedgerPostingResponse]

    @classmethod
    def from_domain(
        cls, transaction: LedgerTransaction
    ) -> "LedgerTransactionResponse":
        return cls(
            ledger_transaction_id=transaction.id,
            reference_type=transaction.reference_type,
            reference_id=transaction.reference_id,
            currency=transaction.currency,
            description=transaction.description,
            debit_total_minor=transaction.debit_total_minor,
            credit_total_minor=transaction.credit_total_minor,
            is_balanced=transaction.is_balanced,
            created_at=transaction.created_at,
            postings=[
                LedgerPostingResponse(
                    account_code=posting.account_code,
                    account_name=posting.account_name,
                    account_type=posting.account_type,
                    direction=posting.direction,
                    amount_minor=posting.amount_minor,
                )
                for posting in transaction.postings
            ],
        )


def build_payments_router(orchestrator: PaymentProcessing) -> APIRouter:
    routes = APIRouter(prefix="/payments", tags=["payments"])

    @routes.post("", response_model=PaymentResponse, status_code=201)
    async def create_payment(
        request: CreatePaymentRequest,
        idempotency_header: str | None = Header(
            default=None, alias="Idempotency-Key"
        ),
        merchant: MerchantPrincipal = Depends(require_merchant),
    ):
        key = idempotency_header or request.idempotency_key
        try:
            payment = await orchestrator.create_payment(
                merchant_id=merchant.merchant_id,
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


    @routes.get("", response_model=PaymentPageResponse)
    async def list_payments(
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        merchant: MerchantPrincipal = Depends(require_merchant),
    ):
        payments, total = await orchestrator.list_payments(
            merchant_id=merchant.merchant_id, limit=limit, offset=offset
        )
        return PaymentPageResponse(
            items=[PaymentResponse.from_domain(payment) for payment in payments],
            total=total,
            limit=limit,
            offset=offset,
        )

    @routes.get("/{payment_id}", response_model=PaymentResponse)
    async def get_payment(
        payment_id: UUID,
        merchant: MerchantPrincipal = Depends(require_merchant),
    ):
        payment = await orchestrator.get_payment(
            payment_id, merchant_id=merchant.merchant_id
        )
        if payment is None:
            raise HTTPException(status_code=404, detail="Payment not found")
        return PaymentResponse.from_domain(payment)

    @routes.get("/{payment_id}/ledger", response_model=LedgerTransactionResponse)
    async def get_payment_ledger(
        payment_id: UUID,
        merchant: MerchantPrincipal = Depends(require_merchant),
    ):
        payment = await orchestrator.get_payment(
            payment_id, merchant_id=merchant.merchant_id
        )
        if payment is None:
            raise HTTPException(status_code=404, detail="Payment not found")
        if payment.status is not PaymentStatus.CAPTURED:
            raise HTTPException(
                status_code=409,
                detail="Ledger postings are created only after a successful capture",
            )
        transaction = await orchestrator.get_ledger_transaction(
            payment_id, merchant_id=merchant.merchant_id
        )
        if transaction is None:
            raise HTTPException(
                status_code=500,
                detail="Captured payment is missing its ledger transaction",
            )
        if not transaction.is_balanced:
            raise HTTPException(
                status_code=500,
                detail="Ledger transaction failed its balance integrity check",
            )
        return LedgerTransactionResponse.from_domain(transaction)

    @routes.post("/{payment_id}/capture", response_model=PaymentResponse)
    async def capture_payment(
        payment_id: UUID,
        merchant: MerchantPrincipal = Depends(require_merchant),
    ):
        try:
            payment = await orchestrator.capture_payment(
                payment_id, merchant_id=merchant.merchant_id
            )
        except PaymentNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except InvalidPaymentTransition as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ProviderOutcomeUnknown as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        return PaymentResponse.from_domain(payment)

    return routes

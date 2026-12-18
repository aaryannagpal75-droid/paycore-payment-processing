from collections import defaultdict
from threading import Lock
from time import monotonic
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api.routes.operations import (
    EventPageResponse,
    EventResponse,
    LedgerTransactionPageResponse,
    ReconciliationReportResponse,
)
from app.api.routes.payments import (
    LedgerTransactionResponse,
    PaymentPageResponse,
    PaymentResponse,
)
from app.domain.payments import IdempotencyConflict, InvalidPaymentTransition, PaymentStatus
from app.modules.payment_processing import PaymentProcessing
from app.modules.payment_processing.errors import PaymentNotFound, ProviderOutcomeUnknown

DEMO_MERCHANT_ID = "merchant-public-demo"
DEMO_MAX_AMOUNT_MINOR = 100_000  # GBP 1,000.00 per simulated payment
RATE_WINDOW_SECONDS = 60
_READ_LIMIT = 120
_WRITE_LIMIT = 8

_rate_lock = Lock()
_rate_buckets: dict[str, list[float]] = defaultdict(list)


class DemoCreatePaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount_minor: int = Field(gt=0, le=DEMO_MAX_AMOUNT_MINOR)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    payment_method: str = Field(default="simulated_card", pattern=r"^simulated_card$")
    idempotency_key: str = Field(min_length=1, max_length=255)


def _rate_limit(request: Request, action: str, maximum: int) -> None:
    """Small per-process limiter for the single-replica public portfolio demo."""
    address = request.client.host if request.client else "unknown"
    bucket_key = f"{address}:{action}"
    now = monotonic()
    cutoff = now - RATE_WINDOW_SECONDS

    with _rate_lock:
        recent = [stamp for stamp in _rate_buckets[bucket_key] if stamp > cutoff]
        if len(recent) >= maximum:
            retry_after = max(1, int(recent[0] + RATE_WINDOW_SECONDS - now))
            _rate_buckets[bucket_key] = recent
            raise HTTPException(
                status_code=429,
                detail="Demo rate limit reached. Please try again shortly.",
                headers={"Retry-After": str(retry_after)},
            )
        recent.append(now)
        _rate_buckets[bucket_key] = recent

        # Bound memory if requests arrive from many distinct addresses.
        if len(_rate_buckets) > 10_000:
            for key, stamps in list(_rate_buckets.items()):
                if not stamps or stamps[-1] <= cutoff:
                    _rate_buckets.pop(key, None)


def build_demo_router(orchestrator: PaymentProcessing) -> APIRouter:
    """Public, fixed-tenant endpoints for the educational PayCore sandbox.

    These routes never accept a merchant ID or real payment credentials.
    Normal merchant endpoints remain protected by Bearer API-key auth.
    """
    routes = APIRouter(prefix="/demo", tags=["public demo"])

    @routes.get("/payments", response_model=PaymentPageResponse)
    async def list_demo_payments(
        request: Request,
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ):
        _rate_limit(request, "read", _READ_LIMIT)
        payments, total = await orchestrator.list_payments(
            merchant_id=DEMO_MERCHANT_ID, limit=limit, offset=offset
        )
        return PaymentPageResponse(
            items=[PaymentResponse.from_domain(payment) for payment in payments],
            total=total,
            limit=limit,
            offset=offset,
        )

    @routes.post("/payments", response_model=PaymentResponse, status_code=201)
    async def create_demo_payment(
        payload: DemoCreatePaymentRequest,
        request: Request,
        idempotency_header: str | None = Header(
            default=None, alias="Idempotency-Key"
        ),
    ):
        _rate_limit(request, "write", _WRITE_LIMIT)
        key = idempotency_header or payload.idempotency_key
        if not key or len(key) > 255:
            raise HTTPException(status_code=422, detail="Invalid idempotency key")
        try:
            payment = await orchestrator.create_payment(
                merchant_id=DEMO_MERCHANT_ID,
                amount_minor=payload.amount_minor,
                currency=payload.currency,
                payment_method="simulated_card",
                idempotency_key=key,
            )
        except IdempotencyConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ProviderOutcomeUnknown as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return PaymentResponse.from_domain(payment)

    @routes.get("/payments/{payment_id}", response_model=PaymentResponse)
    async def get_demo_payment(payment_id: UUID, request: Request):
        _rate_limit(request, "read", _READ_LIMIT)
        payment = await orchestrator.get_payment(
            payment_id, merchant_id=DEMO_MERCHANT_ID
        )
        if payment is None:
            raise HTTPException(status_code=404, detail="Demo payment not found")
        return PaymentResponse.from_domain(payment)

    @routes.post("/payments/{payment_id}/capture", response_model=PaymentResponse)
    async def capture_demo_payment(payment_id: UUID, request: Request):
        _rate_limit(request, "write", _WRITE_LIMIT)
        try:
            payment = await orchestrator.capture_payment(
                payment_id, merchant_id=DEMO_MERCHANT_ID
            )
        except PaymentNotFound as exc:
            raise HTTPException(status_code=404, detail="Demo payment not found") from exc
        except InvalidPaymentTransition as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ProviderOutcomeUnknown as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return PaymentResponse.from_domain(payment)

    @routes.get(
        "/payments/{payment_id}/ledger",
        response_model=LedgerTransactionResponse,
    )
    async def get_demo_payment_ledger(payment_id: UUID, request: Request):
        _rate_limit(request, "read", _READ_LIMIT)
        payment = await orchestrator.get_payment(
            payment_id, merchant_id=DEMO_MERCHANT_ID
        )
        if payment is None:
            raise HTTPException(status_code=404, detail="Demo payment not found")
        if payment.status is not PaymentStatus.CAPTURED:
            raise HTTPException(
                status_code=409,
                detail="Ledger postings are available after a successful capture",
            )
        transaction = await orchestrator.get_ledger_transaction(
            payment_id, merchant_id=DEMO_MERCHANT_ID
        )
        if transaction is None or not transaction.is_balanced:
            raise HTTPException(
                status_code=500,
                detail="Captured payment ledger integrity check failed",
            )
        return LedgerTransactionResponse.from_domain(transaction)

    @routes.get("/events", response_model=EventPageResponse)
    async def list_demo_events(
        request: Request,
        limit: int = Query(default=100, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ):
        _rate_limit(request, "read", _READ_LIMIT)
        events, total = await orchestrator.list_events(
            merchant_id=DEMO_MERCHANT_ID, limit=limit, offset=offset
        )
        return EventPageResponse(
            items=[EventResponse(**event) for event in events],
            total=total,
            limit=limit,
            offset=offset,
        )

    @routes.get("/ledger/transactions", response_model=LedgerTransactionPageResponse)
    async def list_demo_ledger_transactions(
        request: Request,
        limit: int = Query(default=100, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ):
        _rate_limit(request, "read", _READ_LIMIT)
        transactions, total = await orchestrator.list_ledger_transactions(
            merchant_id=DEMO_MERCHANT_ID, limit=limit, offset=offset
        )
        return LedgerTransactionPageResponse(
            items=[
                LedgerTransactionResponse.from_domain(transaction)
                for transaction in transactions
            ],
            total=total,
            limit=limit,
            offset=offset,
        )

    @routes.get("/ledger/summary")
    async def demo_ledger_summary(request: Request):
        _rate_limit(request, "read", _READ_LIMIT)
        accounts = await orchestrator.get_ledger_summary(
            merchant_id=DEMO_MERCHANT_ID
        )
        currencies: dict[str, dict[str, int]] = defaultdict(
            lambda: {"debit_total_minor": 0, "credit_total_minor": 0}
        )
        for account in accounts:
            totals = currencies[account["currency"]]
            totals["debit_total_minor"] += account["debit_total_minor"]
            totals["credit_total_minor"] += account["credit_total_minor"]

        currency_totals = [
            {
                "currency": currency,
                **totals,
                "is_balanced": totals["debit_total_minor"]
                == totals["credit_total_minor"],
            }
            for currency, totals in sorted(currencies.items())
        ]
        return {
            "accounts": accounts,
            "currency_totals": currency_totals,
            "is_balanced": all(item["is_balanced"] for item in currency_totals),
        }

    @routes.get("/reconciliation/report", response_model=ReconciliationReportResponse)
    async def demo_reconciliation_report(request: Request):
        _rate_limit(request, "read", _READ_LIMIT)
        report = await orchestrator.get_reconciliation_report(
            merchant_id=DEMO_MERCHANT_ID
        )
        return ReconciliationReportResponse(**report)

    return routes

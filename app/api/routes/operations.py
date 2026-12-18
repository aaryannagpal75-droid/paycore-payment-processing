from collections import defaultdict
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.api.routes.payments import LedgerTransactionResponse
from app.modules.payment_processing import PaymentProcessing
from app.security.api_keys import MerchantPrincipal, require_merchant


class EventResponse(BaseModel):
    event_id: UUID
    payment_id: UUID
    event_type: str
    event_data: dict
    created_at: datetime


class EventPageResponse(BaseModel):
    items: list[EventResponse]
    total: int
    limit: int
    offset: int


class LedgerTransactionPageResponse(BaseModel):
    items: list[LedgerTransactionResponse]
    total: int
    limit: int
    offset: int


class ReconciliationCurrencyResponse(BaseModel):
    currency: str
    captured_payment_total_minor: int
    ledger_debit_total_minor: int
    ledger_credit_total_minor: int
    debit_variance_minor: int
    credit_variance_minor: int
    is_balanced: bool
    is_reconciled: bool


class ReconciliationExceptionResponse(BaseModel):
    exception_type: str
    payment_id: UUID
    currency: str
    expected_amount_minor: int | None = None
    ledger_currency: str | None = None
    ledger_debit_total_minor: int | None = None
    ledger_credit_total_minor: int | None = None
    posting_debit_total_minor: int | None = None
    posting_credit_total_minor: int | None = None
    posting_count: int | None = None
    reasons: list[str] | None = None
    message: str


class ReconciliationReportResponse(BaseModel):
    is_reconciled: bool
    captured_payment_count: int
    ledger_transaction_count: int
    matched_payment_count: int
    exception_count: int
    currency_totals: list[ReconciliationCurrencyResponse]
    exceptions: list[ReconciliationExceptionResponse]

def build_operations_router(orchestrator: PaymentProcessing) -> APIRouter:
    routes = APIRouter(tags=["operations"])

    @routes.get("/events", response_model=EventPageResponse)
    async def list_events(
        limit: int = Query(default=100, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        merchant: MerchantPrincipal = Depends(require_merchant),
    ):
        events, total = await orchestrator.list_events(
            merchant_id=merchant.merchant_id, limit=limit, offset=offset
        )
        return EventPageResponse(
            items=[EventResponse(**event) for event in events],
            total=total,
            limit=limit,
            offset=offset,
        )

    @routes.get("/ledger/transactions", response_model=LedgerTransactionPageResponse)
    async def list_ledger_transactions(
        limit: int = Query(default=100, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        merchant: MerchantPrincipal = Depends(require_merchant),
    ):
        transactions, total = await orchestrator.list_ledger_transactions(
            merchant_id=merchant.merchant_id, limit=limit, offset=offset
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

    @routes.get("/reconciliation/report", response_model=ReconciliationReportResponse)
    async def reconciliation_report(
        merchant: MerchantPrincipal = Depends(require_merchant),
    ):
        report = await orchestrator.get_reconciliation_report(
            merchant_id=merchant.merchant_id
        )
        return ReconciliationReportResponse(**report)

    @routes.get("/ledger/summary")
    async def ledger_summary(
        merchant: MerchantPrincipal = Depends(require_merchant),
    ):
        accounts = await orchestrator.get_ledger_summary(
            merchant_id=merchant.merchant_id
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

    return routes

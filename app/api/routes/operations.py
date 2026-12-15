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

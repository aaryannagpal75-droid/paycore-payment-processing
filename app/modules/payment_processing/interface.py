from typing import Any, Protocol
from uuid import UUID

from app.domain.ledger import LedgerTransaction
from app.domain.payments import Payment


class PaymentProcessing(Protocol):
    """Small public interface used by application callers."""

    async def create_payment(
        self,
        *,
        merchant_id: str,
        amount_minor: int,
        currency: str,
        payment_method: str,
        idempotency_key: str,
    ) -> Payment:
        ...

    async def get_payment(
        self, payment_id: UUID, *, merchant_id: str
    ) -> Payment | None:
        ...

    async def capture_payment(
        self, payment_id: UUID, *, merchant_id: str
    ) -> Payment:
        ...


    async def list_payments(
        self, *, merchant_id: str, limit: int = 50, offset: int = 0
    ) -> tuple[list[Payment], int]:
        ...

    async def list_events(
        self, *, merchant_id: str, limit: int = 100, offset: int = 0
    ) -> tuple[list[dict[str, Any]], int]:
        ...

    async def list_ledger_transactions(
        self, *, merchant_id: str, limit: int = 100, offset: int = 0
    ) -> tuple[list[LedgerTransaction], int]:
        ...

    async def get_ledger_summary(self, *, merchant_id: str) -> list[dict[str, Any]]:
        ...

    async def get_reconciliation_report(self, *, merchant_id: str) -> dict[str, Any]:
        ...

    async def check_database(self) -> bool:
        ...

    async def get_ledger_transaction(
        self, payment_id: UUID, *, merchant_id: str
    ) -> LedgerTransaction | None:
        ...

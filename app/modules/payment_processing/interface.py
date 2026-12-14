from typing import Protocol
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

    async def get_payment(self, payment_id: UUID) -> Payment | None:
        ...

    async def capture_payment(self, payment_id: UUID) -> Payment:
        ...

    async def get_ledger_transaction(
        self, payment_id: UUID
    ) -> LedgerTransaction | None:
        ...

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from enum import Enum
from uuid import UUID, uuid4


class PaymentStatus(str, Enum):
    PENDING = "pending"
    AUTHORIZED = "authorized"
    REQUIRES_ACTION = "requires_action"
    FAILED = "failed"
    CANCELLED = "cancelled"


class InvalidPaymentTransition(ValueError):
    """Raised when a payment lifecycle transition is not allowed."""


@dataclass(frozen=True)
class Payment:
    id: UUID
    merchant_id: str
    amount_minor: int
    currency: str
    payment_method: str
    idempotency_key: str
    status: PaymentStatus
    provider_name: str | None
    provider_reference: str | None
    created_at: datetime

    @classmethod
    def pending(
        cls,
        merchant_id: str,
        amount_minor: int,
        currency: str,
        payment_method: str,
        idempotency_key: str,
    ) -> "Payment":
        return cls(
            id=uuid4(),
            merchant_id=merchant_id,
            amount_minor=amount_minor,
            currency=currency,
            payment_method=payment_method,
            idempotency_key=idempotency_key,
            status=PaymentStatus.PENDING,
            provider_name=None,
            provider_reference=None,
            created_at=datetime.now(timezone.utc),
        )

    def with_authorization(
        self, provider_name: str, provider_reference: str
    ) -> "Payment":
        if self.status is not PaymentStatus.PENDING:
            raise InvalidPaymentTransition(
                f"Cannot authorize payment from state {self.status.value}"
            )
        return replace(
            self,
            status=PaymentStatus.AUTHORIZED,
            provider_name=provider_name,
            provider_reference=provider_reference,
        )

    def with_failure(self, provider_name: str) -> "Payment":
        if self.status is not PaymentStatus.PENDING:
            raise InvalidPaymentTransition(
                f"Cannot fail payment from state {self.status.value}"
            )
        return replace(
            self,
            status=PaymentStatus.FAILED,
            provider_name=provider_name,
        )

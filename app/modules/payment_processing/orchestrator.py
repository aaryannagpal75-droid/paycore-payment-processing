import hashlib
import json
from typing import Any, Protocol
from uuid import UUID

from app.domain.ledger import LedgerTransaction
from app.domain.payments import (
    IdempotencyConflict,
    InvalidPaymentTransition,
    Payment,
)
from app.modules.providers.interface import (
    AuthorizationCommand,
    CaptureCommand,
    PaymentProvider,
)
from app.modules.payment_processing.errors import (
    PaymentNotFound,
    ProviderOutcomeUnknown,
)


class PaymentRepository(Protocol):
    async def create_or_get(
        self, payment: Payment, request_fingerprint: str
    ) -> tuple[Payment, bool]:
        ...

    async def save(self, payment: Payment) -> None:
        ...

    async def get(
        self, payment_id: UUID, *, merchant_id: str
    ) -> Payment | None:
        ...

    async def get_ledger_transaction(
        self, payment_id: UUID, *, merchant_id: str
    ) -> LedgerTransaction | None:
        ...

    async def list_payments(
        self, *, merchant_id: str, limit: int = 50, offset: int = 0
    ) -> tuple[list[Payment], int]:
        ...

    async def list_payment_events(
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

    async def claim_capture(
        self, payment_id: UUID, *, merchant_id: str
    ) -> tuple[Payment | None, bool]:
        ...

    async def finish_capture(self, payment: Payment) -> Payment:
        ...


class PaymentOrchestrator:
    def __init__(
        self,
        repository: PaymentRepository,
        provider: PaymentProvider,
    ) -> None:
        self._repository = repository
        self._provider = provider

    async def create_payment(
        self,
        *,
        merchant_id: str,
        amount_minor: int,
        currency: str,
        payment_method: str,
        idempotency_key: str,
    ) -> Payment:
        if amount_minor <= 0:
            raise ValueError("amount_minor must be greater than zero")
        if len(currency) != 3 or not currency.isalpha():
            raise ValueError("currency must be a three-letter code")
        if not merchant_id.strip():
            raise ValueError("merchant_id is required")
        if not idempotency_key.strip():
            raise ValueError("idempotency_key is required")

        normalized_currency = currency.upper()
        request_data = {
            "amount_minor": amount_minor,
            "currency": normalized_currency,
            "payment_method": payment_method,
        }
        request_fingerprint = hashlib.sha256(
            json.dumps(request_data, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

        payment = Payment.pending(
            merchant_id=merchant_id,
            amount_minor=amount_minor,
            currency=normalized_currency,
            payment_method=payment_method,
            idempotency_key=idempotency_key,
        )
        payment, created = await self._repository.create_or_get(
            payment, request_fingerprint
        )

        # An existing request is returned as-is. Never repeat an uncertain provider call.
        if not created:
            return payment

        try:
            result = await self._provider.authorize(
                AuthorizationCommand(
                    amount_minor=amount_minor,
                    currency=normalized_currency,
                    reference=str(payment.id),
                )
            )
        except Exception as exc:
            # The durable PENDING record is deliberately retained for later reconciliation.
            raise ProviderOutcomeUnknown(
                "Authorization outcome is unknown; payment remains pending."
            ) from exc

        if result.approved:
            payment = payment.with_authorization(
                result.provider_name, result.provider_reference
            )
        else:
            payment = payment.with_failure(result.provider_name)

        await self._repository.save(payment)
        return payment

    async def get_payment(
        self, payment_id: UUID, *, merchant_id: str
    ) -> Payment | None:
        return await self._repository.get(payment_id, merchant_id=merchant_id)

    async def get_ledger_transaction(
        self, payment_id: UUID, *, merchant_id: str
    ) -> LedgerTransaction | None:
        return await self._repository.get_ledger_transaction(
            payment_id, merchant_id=merchant_id
        )

    async def list_payments(
        self, *, merchant_id: str, limit: int = 50, offset: int = 0
    ) -> tuple[list[Payment], int]:
        return await self._repository.list_payments(
            merchant_id=merchant_id, limit=limit, offset=offset
        )

    async def list_events(
        self, *, merchant_id: str, limit: int = 100, offset: int = 0
    ) -> tuple[list[dict[str, Any]], int]:
        return await self._repository.list_payment_events(
            merchant_id=merchant_id, limit=limit, offset=offset
        )

    async def list_ledger_transactions(
        self, *, merchant_id: str, limit: int = 100, offset: int = 0
    ) -> tuple[list[LedgerTransaction], int]:
        return await self._repository.list_ledger_transactions(
            merchant_id=merchant_id, limit=limit, offset=offset
        )

    async def get_ledger_summary(self, *, merchant_id: str) -> list[dict[str, Any]]:
        return await self._repository.get_ledger_summary(merchant_id=merchant_id)

    async def get_reconciliation_report(self, *, merchant_id: str) -> dict[str, Any]:
        return await self._repository.get_reconciliation_report(merchant_id=merchant_id)

    async def check_database(self) -> bool:
        return await self._repository.check_database()

    async def capture_payment(self, payment_id: UUID, *, merchant_id: str) -> Payment:
        payment, claimed = await self._repository.claim_capture(
            payment_id, merchant_id=merchant_id
        )
        if payment is None:
            raise PaymentNotFound(f"Payment {payment_id} was not found")
        if not claimed:
            raise InvalidPaymentTransition(
                f"Cannot capture payment from state {payment.status.value}"
            )
        if not payment.provider_reference:
            raise InvalidPaymentTransition(
                "An authorized payment must have a provider reference"
            )

        try:
            result = await self._provider.capture(
                CaptureCommand(
                    provider_reference=payment.provider_reference,
                    amount_minor=payment.amount_minor,
                    idempotency_key=f"{payment.id}:capture",
                )
            )
        except Exception as exc:
            # Keep CAPTURING: an unknown result must not be retried blindly.
            raise ProviderOutcomeUnknown(
                "Capture outcome is unknown; payment remains capturing for reconciliation."
            ) from exc

        if result.approved:
            completed = payment.with_capture_success(result.provider_reference)
        else:
            completed = payment.with_capture_failure()

        return await self._repository.finish_capture(completed)

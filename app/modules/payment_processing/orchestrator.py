from dataclasses import dataclass
from uuid import UUID

from app.domain.payments import Payment
from app.modules.providers.interface import (
    AuthorizationCommand,
    PaymentProvider,
)


class IdempotencyConflict(ValueError):
    """An idempotency key was reused with different request data."""


@dataclass
class InMemoryPaymentRepository:
    """Temporary repository for the first runnable vertical slice."""

    payments: dict[UUID, Payment]
    idempotency: dict[tuple[str, str], tuple[tuple, UUID]]

    def __init__(self) -> None:
        self.payments = {}
        self.idempotency = {}

    async def save(self, payment: Payment) -> None:
        self.payments[payment.id] = payment

    async def get(self, payment_id: UUID) -> Payment | None:
        return self.payments.get(payment_id)


class PaymentOrchestrator:
    def __init__(
        self,
        repository: InMemoryPaymentRepository,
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

        fingerprint = (amount_minor, currency.upper(), payment_method)
        key = (merchant_id, idempotency_key)
        prior = self._repository.idempotency.get(key)

        if prior:
            prior_fingerprint, prior_payment_id = prior
            if prior_fingerprint != fingerprint:
                raise IdempotencyConflict(
                    "Idempotency key was already used with different input"
                )
            existing = await self._repository.get(prior_payment_id)
            if existing is None:
                raise RuntimeError("Idempotency record has no payment")
            return existing

        payment = Payment.pending(
            merchant_id=merchant_id,
            amount_minor=amount_minor,
            currency=currency.upper(),
            payment_method=payment_method,
            idempotency_key=idempotency_key,
        )

        # Persist intent and claim key before provider execution.
        await self._repository.save(payment)
        self._repository.idempotency[key] = (fingerprint, payment.id)

        result = await self._provider.authorize(
            AuthorizationCommand(
                amount_minor=amount_minor,
                currency=currency.upper(),
                reference=str(payment.id),
            )
        )

        if result.approved:
            payment = payment.with_authorization(
                result.provider_name, result.provider_reference
            )
        else:
            payment = payment.with_failure(result.provider_name)

        await self._repository.save(payment)
        return payment

    async def get_payment(self, payment_id: UUID) -> Payment | None:
        return await self._repository.get(payment_id)

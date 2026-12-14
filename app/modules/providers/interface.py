from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class AuthorizationCommand:
    amount_minor: int
    currency: str
    reference: str


@dataclass(frozen=True)
class ProviderResult:
    approved: bool
    provider_name: str
    provider_reference: str
    message: str | None = None


class PaymentProvider(Protocol):
    """Internal seam implemented by each provider adapter."""

    async def authorize(
        self, command: AuthorizationCommand
    ) -> ProviderResult:
        ...

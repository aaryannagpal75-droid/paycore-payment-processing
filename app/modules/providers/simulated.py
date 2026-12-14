from uuid import uuid4

from app.modules.providers.interface import (
    AuthorizationCommand,
    ProviderResult,
)


class SimulatedPaymentProvider:
    """Deterministic provider simulator; never moves real money."""

    name = "simulated"

    async def authorize(
        self, command: AuthorizationCommand
    ) -> ProviderResult:
        # Educational decline rule to make failure handling testable.
        if command.amount_minor > 1_000_000:
            return ProviderResult(
                approved=False,
                provider_name=self.name,
                provider_reference=f"sim_{uuid4().hex}",
                message="Simulated amount limit exceeded",
            )

        return ProviderResult(
            approved=True,
            provider_name=self.name,
            provider_reference=f"sim_{uuid4().hex}",
            message="Simulated authorization approved",
        )

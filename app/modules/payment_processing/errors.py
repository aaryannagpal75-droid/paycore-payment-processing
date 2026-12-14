class PaymentNotFound(LookupError):
    """The requested payment does not exist."""


class ProviderOutcomeUnknown(RuntimeError):
    """The provider may have acted, but its outcome could not be confirmed."""

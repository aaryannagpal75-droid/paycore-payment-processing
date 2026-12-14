# PayCore architecture

## Architectural style

PayCore is a modular monolith. The HTTP layer calls the Payment Processing public interface. The orchestration implementation depends on internal seams: PaymentRepository and PaymentProvider.

## Deep module

Callers express payment intent. Payment Processing owns request validation, idempotency decisions, provider orchestration and lifecycle transitions. The HTTP API does not know SQLAlchemy details or simulator-specific behavior.

## Adapters

- `SqlPaymentRepository` implements durable storage using async SQLAlchemy.
- `SimulatedPaymentProvider` implements authorization and capture without moving money.

The repository interface and provider protocol are private implementation seams. They are not exposed to application callers.

## v0.2 payment flow

**Create:** validate request -> fingerprint request -> insert pending payment under a unique merchant/idempotency-key constraint -> authorize through provider -> persist authorized or failed state -> return normalized result.

**Capture:** atomically claim authorized payment as capturing -> call provider with a stable capture idempotency key -> persist captured or capture_failed -> return normalized result.

## Data ownership

PostgreSQL owns durable payment state and payment lifecycle events. Provider references are stored for later lookup. The authoritative accounting ledger is intentionally not implemented in v0.2.

## Uncertain outcomes

If a provider request raises an exception after it may have been sent, the record remains pending (authorization) or capturing (capture). The module does not blindly retry. Recovery and reconciliation must resolve the provider outcome in a later milestone.

## Current limitations

- Capture is full-amount only; partial captures are not implemented.
- There is no ledger or settlement model.
- There is no automatic recovery worker for pending/capturing unknown outcomes.
- Webhook inbox, signature verification and outbox delivery are not implemented.
- API authentication, merchant authorization and rate limiting are not implemented.
- The provider adapter is simulated and does not move funds.

## Next milestones

1. Add ledger accounts, balanced postings and immutable posting references.
2. Add refund operations with atomic refundable-balance reservations.
3. Add provider webhook inbox and transactional outbox.
4. Add reconciliation and controlled recovery for unknown provider outcomes.
5. Add API authentication, merchant authorization and operational monitoring.

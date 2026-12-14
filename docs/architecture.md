# PayCore architecture

## Architectural style

PayCore starts as a modular monolith. The HTTP layer calls the Payment Processing module. The orchestration implementation depends on internal seams such as PaymentProvider and the payment repository.

## Module depth

Callers express payment intent. The module owns validation, idempotency, provider interaction and lifecycle decisions. Provider-specific behavior remains behind adapters.

## First vertical slice

POST /payments -> validate -> idempotency lookup -> persist intent -> simulated authorization -> persist result -> return normalized payment.

## Current limitations

- Repository and idempotency records are in memory and disappear on restart.
- The first version authorizes only; capture, cancellation, refunds and ledger posting are future milestones.
- Provider simulator is educational and does not move money.
- Authentication and merchant isolation are not implemented yet.
- Durable retries, webhooks, outbox and reconciliation are not implemented yet.

## Next milestones

1. Introduce PostgreSQL repository and migrations.
2. Add durable idempotency and concurrency protection.
3. Add capture and cancellation state transitions.
4. Add a separate ledger module with balanced, immutable postings.
5. Add refund reservations and idempotent refund operations.
6. Add transactional outbox, webhook inbox and reconciliation.

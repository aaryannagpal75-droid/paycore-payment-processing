# PayCore architecture

## Architectural style

PayCore is a modular monolith. The HTTP layer calls the Payment Processing public interface. The orchestration implementation depends on internal seams: PaymentRepository and PaymentProvider.

## Deep module

Callers express payment intent. Payment Processing owns request validation, idempotency decisions, provider orchestration and lifecycle transitions. The HTTP API does not know SQLAlchemy details or simulator-specific behavior.

## Adapters

- `SqlPaymentRepository` implements durable storage using async SQLAlchemy.
- `SimulatedPaymentProvider` implements authorization and capture without moving money.

The repository interface and provider protocol are internal implementation seams. They are not exposed to application callers.

## v0.3 payment and ledger flow

**Create:** validate request -> fingerprint request -> insert pending payment under a unique merchant/idempotency-key constraint -> authorize through provider -> persist authorized or failed state -> return normalized result.

**Capture:** atomically claim authorized payment as capturing -> call provider with a stable capture idempotency key -> start a database transaction -> persist captured state and lifecycle event -> write the ledger journal header and debit/credit lines -> commit all local changes together.

## Double-entry accounting

A successful capture debits the processor-clearing asset account and credits the merchant-payable liability account by the captured amount. The journal header has equal debit and credit totals. The source reference is unique per payment capture.

No posting is made for authorization alone, a declined capture, or a provider outcome that is still uncertain. Payment events remain distinct from ledger postings: one describes lifecycle history, the other records accounting impact.

## Uncertain outcomes

If a provider request raises an exception after it may have been sent, the record remains pending (authorization) or capturing (capture). The module does not blindly retry. Reconciliation and controlled recovery remain future work.

## Current limitations

- Capture is full-amount only; partial captures are not implemented.
- The ledger currently records gross capture movement only; fees, settlement and refunds are not implemented.
- There is no automatic recovery worker for pending/capturing unknown outcomes.
- Webhook inbox, signature verification and outbox delivery are not implemented.
- API authentication, merchant authorization and rate limiting are not implemented.
- The provider adapter is simulated and does not move funds.

## Next milestones

1. Add refund and reversal workflows with atomic balance reservations.
2. Add settlement batches and processor-fee postings.
3. Add provider webhook inbox and transactional outbox.
4. Add reconciliation and controlled recovery for unknown provider outcomes.
5. Add API authentication, merchant authorization and operational monitoring.

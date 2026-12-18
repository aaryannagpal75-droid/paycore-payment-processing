# PayCore architecture

## Architectural style

PayCore is a **modular monolith**. One FastAPI application exposes the HTTP API. The HTTP layer delegates payment use cases to the Payment Processing module, which depends on two internal seams:

- PaymentRepository for durable payment, event and ledger persistence.
- PaymentProvider for authorization and capture.

The supplied provider adapter is a simulator. The application does not move money or call a real processor.

## Component view

~~~mermaid
flowchart LR
    Client["Merchant client"] --> Routes["FastAPI routes"]
    Routes --> Auth["API-key authentication"]
    Auth --> Processing["Payment Processing"]
    Processing --> Provider["Simulated provider"]
    Processing --> Repository["SQLAlchemy repository"]
    Repository --> Database[("PostgreSQL")]
    Routes --> Operations["Operations endpoints"]
    Operations --> Repository
    Repository --> Journal["Capture journal"]
    Repository --> Reconcile["Reconciliation report"]
~~~

## Payment creation

1. Authenticate the caller and derive the merchant identity from the validated API key.
2. Validate the payment request. The request does not accept a caller-supplied merchant ID.
3. Build a request fingerprint and attempt to persist the payment using the merchant-scoped idempotency key.
4. If the same key and same request were already processed, return the existing payment. If the key is reused with different input, return a conflict.
5. Ask the simulated provider to authorize the payment and persist the resulting state and lifecycle event.

A database uniqueness constraint on merchant ID plus idempotency key arbitrates concurrent create requests.

## Capture and accounting boundary

1. A conditional database update claims a payment in authorized or capture_failed state by moving it to capturing.
2. Only the request that successfully claims the row calls the provider adapter.
3. When capture is confirmed, a single database transaction persists the captured state, the lifecycle event, the ledger transaction header and its debit/credit postings.
4. If local persistence fails, the transaction rolls back rather than leaving a partial journal.

The current chart of accounts includes:

- processor_clearing — asset account debited for a successful capture.
- merchant_payable — liability account credited for the same amount.

Money is represented as integer minor units with an explicit currency code. A successful capture writes equal debit and credit totals.

## Authentication and merchant isolation

- Callers authenticate with an HTTP Bearer API key.
- Configuration stores SHA-256 hashes mapped to merchant IDs; raw API keys are not stored in the registry.
- The authenticated key establishes the merchant identity. The client cannot choose another merchant by submitting a merchant ID.
- Payment, event, ledger and reconciliation queries include the authenticated merchant scope.
- Authentication fails closed when the key registry is empty or the supplied key is invalid.

The current milestone uses configuration-based key provisioning and revocation. It does not include a merchant administration console.

## Payment-to-ledger reconciliation

GET /reconciliation/report compares the authenticated merchant's captured payments with their capture journal transactions. It checks that each captured payment has one matching journal, the currency and amounts agree, the journal header balances, the posting lines balance, and the expected two postings exist.

The report returns per-currency captured totals, debit and credit posting totals, variances, match counts and exceptions. It can flag missing journals, duplicate journals, mismatched journals and capture journals associated with payments that are not captured.

This is an **internal payment-to-ledger consistency report**. It does not compare against external processor statements, bank statements or settlement files.

## Persistence

- PostgreSQL is the deployed persistence adapter.
- Async SQLAlchemy manages database access.
- Alembic manages versioned schema migrations.
- SQLite is used for isolated automated tests.
- Payment state changes, event records and capture journal postings are persisted through repository operations.

## Uncertain provider outcomes

A provider timeout or exception does not prove that the provider did nothing. When an authorization or capture outcome is uncertain, the payment remains in an unresolved state (pending or capturing) rather than being blindly retried.

Automatic provider-status recovery, webhook ingestion and an operational recovery worker are not implemented yet. These are deliberate limitations of the current educational milestone.

## Current scope and limitations

- Authorization and full capture are simulated; partial capture is not implemented.
- Refunds, reversals, fees and settlement are not implemented.
- There is no provider webhook inbox or transactional outbox.
- There is no automatic recovery worker for unknown provider outcomes.
- API rate limiting, per-key permissions and administrative audit trails are not implemented.
- The project is not a production payment processor and makes no compliance certification claim.

## Possible future milestones

1. Refund and reversal workflows with clear ledger semantics.
2. Fee accounting and settlement batches.
3. Signed provider webhook ingestion and transactional outbox delivery.
4. Controlled recovery for uncertain provider outcomes.
5. Rate limiting, richer authorization policies and operational monitoring.

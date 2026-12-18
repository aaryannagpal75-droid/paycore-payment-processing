# Database schema

PayCore v0.6 uses PostgreSQL with asynchronous SQLAlchemy sessions and Alembic migrations. The automated test suite uses isolated SQLite databases.

## Payments

The payments table stores one row per payment intent. It includes the merchant ID, amount in integer minor units, currency, payment method, idempotency key, request fingerprint, status and simulated provider/capture references.

The pair merchant_id + idempotency_key is unique. The request fingerprint prevents the same idempotency key from being reused with different payment input.

## Payment events

The payment_events table stores lifecycle history associated with each payment. Events are operational history; they are not accounting entries. Examples include payment creation, capture claim, successful capture and failed capture.

## Merchant identity and API keys

Merchant API-key configuration is held outside the database in the PAYCORE_API_KEYS environment variable. Each entry maps a merchant ID to a SHA-256 API-key hash. Raw API keys are not stored in the database or committed to the repository.

The merchant ID is attached to payment records and is used to scope payment and operations queries. There is no separate merchant administration table in this milestone.

## Ledger accounts

The initial chart of accounts contains:

| Account code | Account name | Type |
|---|---|---|
| processor_clearing | Processor clearing | Asset |
| merchant_payable | Merchant payable | Liability |

Account codes are unique. Ledger transactions carry a currency, so balances are reported by account and currency.

## Ledger transactions

One ledger transaction header represents one accounting event. It includes a source reference, currency, description, debit total and credit total.

The pair reference_type + reference_id is unique. For captures, the source type is payment_capture and the source ID is the payment UUID.

Database constraints require a positive debit total and equal debit and credit header totals.

## Ledger postings

Each journal transaction has posting lines linked to ledger accounts. Every posting has a direction (debit or credit) and a positive integer amount in minor units.

A transaction/account/direction combination is unique. The application also checks that the actual debit lines and credit lines sum to the declared journal totals.

## Consistency rules

- Merchant/idempotency-key uniqueness is enforced by the database.
- Capture is claimed with a conditional update from authorized or capture_failed to capturing.
- Capture completion is conditional on the payment still being in capturing.
- A successful capture writes one balanced journal transaction with the captured payment state in a single database transaction.
- The journal source reference prevents duplicate capture journal headers.
- A ledger posting is not created for authorization alone or a definitively failed capture.
- Unknown provider outcomes remain unresolved; the application does not assume that a timeout means failure.

## Reconciliation

The merchant-scoped reconciliation report compares captured payment amounts with their capture journal headers and actual posting lines. It checks currency consistency, expected amounts, balanced debits and credits, and the expected two posting lines.

The report groups captured totals, debit totals, credit totals and variances by currency. It reports exceptions rather than silently treating a mismatch as reconciled.

This report is an internal consistency check on PayCore's own database. It is not an external processor or bank settlement reconciliation.

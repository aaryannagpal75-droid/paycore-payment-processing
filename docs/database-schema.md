# Database schema

PayCore v0.3 uses PostgreSQL with async SQLAlchemy sessions and Alembic migrations. SQLite is used for isolated automated tests.

## Payments and payment events

The `payments` table stores one row per payment intent. Merchant and idempotency key are unique together. The request fingerprint prevents the same key being reused with different payment input.

The `payment_events` table stores append-only lifecycle history associated with each payment. These events are operational history, not accounting entries.

## Ledger accounts

The initial chart of accounts contains:

| Account code | Account name | Type |
|---|---|---|
| `processor_clearing` | Processor clearing | Asset |
| `merchant_payable` | Merchant payable | Liability |

Account codes are unique. Journal entries carry the currency, so reporting must group balances by both account and currency.

## Ledger transactions

One journal header represents one accounting event. A transaction includes a source reference, currency, description, debit total and credit total.

The pair `reference_type` + `reference_id` is unique. For v0.3, the source type is `payment_capture` and the source ID is the payment UUID.

Database checks require a positive debit total and equal debit and credit totals.

## Ledger postings

Each journal transaction has posting lines linked to an account. Every posting has a direction (debit or credit) and a positive integer minor-unit amount. A transaction/account/direction combination is unique.

The application verifies that the actual debit lines and credit lines each sum to the declared journal totals. The payment capture status change, journal header and posting lines commit in a single database transaction.

## Consistency notes

- Merchant/idempotency-key uniqueness is enforced by the database.
- Capture is claimed with a conditional update from `authorized` or `capture_failed` to `capturing`.
- Capture completion is conditional on the current state still being `capturing`.
- A successful capture writes one balanced journal transaction atomically with the `captured` payment state.
- A unique source reference prevents duplicate capture journals.
- Unknown provider outcomes remain in `capturing`; no ledger entry is written until capture is confirmed.

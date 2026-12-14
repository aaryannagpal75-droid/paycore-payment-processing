# Database schema

v0.2 uses PostgreSQL with SQLAlchemy async sessions and Alembic migrations.

## payments

One row per payment intent. Important columns:

- `id`: UUID primary key.
- `merchant_id`, `idempotency_key`: unique together.
- `request_fingerprint`: SHA-256 fingerprint of amount, currency and payment method.
- `amount_minor`, `currency`: integer minor-unit amount and ISO-style currency code.
- `status`: lifecycle state.
- `provider_reference`: authorization reference returned by the provider adapter.
- `capture_reference`, `captured_amount_minor`, `captured_at`: capture result.

## payment_events

Append-only lifecycle history associated with a payment. v0.2 writes creation and state-transition events in the same database transaction as the payment change.

## Consistency notes

- The unique merchant/idempotency-key constraint is the final arbiter under concurrent create requests.
- Capture is claimed with a conditional update from `authorized` or `capture_failed` to `capturing`.
- Capture completion is conditional on the current state still being `capturing`.
- The authoritative ledger is not part of v0.2; payment events are not accounting entries.

# Public PayCore demo API

PayCore exposes a deliberately limited, unauthenticated API surface for its public educational demo. All requests are fixed to the `merchant-public-demo` tenant. The client cannot select a merchant, use a real payment method, or supply customer/card details.

## Safety boundaries

- Every operation uses the deterministic simulated provider. No real payment credentials or funds are accepted or moved.
- Each payment is capped at 100,000 minor units (GBP 1,000.00).
- Public reads and writes are rate-limited per source address in the API process. The Railway API should remain at a single replica unless the limiter is moved to shared storage.
- The public demo tenant is isolated from authenticated merchant tenants.
- Authenticated merchant routes such as `/payments`, `/events`, and `/reconciliation/report` remain protected by Bearer API keys.
- CORS only permits the published Wix origin, but CORS is not authentication; the fixed demo tenant and server-side controls are the security boundary.
- Do not use this public demo surface for production payment processing.

## Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | API and database health |
| GET | `/demo/payments` | List public demo payments |
| POST | `/demo/payments` | Create a simulated authorization |
| GET | `/demo/payments/{payment_id}` | Read a demo payment |
| POST | `/demo/payments/{payment_id}/capture` | Capture an authorized demo payment |
| GET | `/demo/payments/{payment_id}/ledger` | Read its double-entry journal |
| GET | `/demo/events` | List demo lifecycle events |
| GET | `/demo/ledger/transactions` | List demo journal entries |
| GET | `/demo/ledger/summary` | Read demo balances |
| GET | `/demo/reconciliation/report` | Reconcile demo captures to journals |

A create request accepts `amount_minor`, a three-letter uppercase `currency`, `payment_method: simulated_card`, and an `idempotency_key`. The same key and request returns the original payment; conflicting reuse returns HTTP 409.

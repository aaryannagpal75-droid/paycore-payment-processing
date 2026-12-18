# Payment lifecycle

## States

- pending: the payment intent has been persisted; authorization has not been confirmed.
- authorized: the simulated provider approved authorization.
- capturing: a capture request atomically claimed the payment and is awaiting a provider outcome.
- captured: the simulated provider confirmed capture.
- capture_failed: the provider definitively declined capture; another capture attempt can be claimed.
- failed: authorization was definitively declined.
- requires_action: reserved for a future customer-authentication flow.
- cancelled: reserved for a future cancellation operation.

## Supported transitions

~~~text
pending -> authorized | failed
authorized -> capturing
capture_failed -> capturing
capturing -> captured | capture_failed
~~~

Capture is full-amount only. Partial capture is not supported.

## Concurrency and idempotency

The repository uses a conditional database update to move a payment from authorized (or capture_failed) to capturing. Only the request that successfully updates the row may call the provider. Repeated or concurrent capture requests cannot both claim the same payment.

Payment creation uses a durable idempotency key scoped to the merchant. Reusing the same key with the same request returns the existing payment; reusing it with different payment input returns a conflict.

## Unknown provider outcomes

A provider request can time out after it may have been sent. A timeout is not evidence that the provider did nothing.

When the outcome is uncertain, the payment remains in pending (authorization) or capturing (capture). The system does not blindly retry. A controlled provider-status recovery workflow and webhook ingestion are future work.

## Financial meaning

Authorization is not capture. Capture is not settlement.

A successful simulated capture writes a double-entry journal: debit processor clearing and credit merchant payable for equal amounts. The payment state, capture event and journal entries commit together in one database transaction.

The v0.6 reconciliation report compares captured payments with the corresponding local capture journals. It does not reconcile against external processor statements or confirm bank settlement.

PayCore simulates provider responses. It does not connect to banking rails, move customer funds or process real payment credentials.

# Payment lifecycle

## States in v0.2

- `pending`: payment intent has been persisted; authorization has not been confirmed.
- `authorized`: simulated provider approved authorization.
- `capturing`: one capture request has atomically claimed the payment and is awaiting a provider outcome.
- `captured`: provider confirmed capture.
- `capture_failed`: provider definitively declined capture; another capture attempt can be claimed.
- `failed`: authorization was definitively declined.
- `requires_action`: reserved for a future customer-authentication flow.
- `cancelled`: reserved for a future cancellation operation.

## Transitions

```text
pending -> authorized | failed
authorized -> capturing
capture_failed -> capturing
capturing -> captured | capture_failed
```

Capture is full-amount only in v0.2. Partial capture is not supported.

## Concurrency and unknown provider outcomes

The repository uses a conditional database update to change a payment from `authorized` (or `capture_failed`) to `capturing`. Only the request that updates one row may call the provider. A repeated capture request observes the non-capturable state and receives a conflict.

The provider capture receives a stable idempotency key derived from the payment ID. If the provider call raises an exception, the payment remains `capturing`; the system must reconcile that outcome before trying again. A timeout is not evidence that the provider did nothing.

## Financial meaning

Authorization is not capture. Capture is not settlement. v0.2 simulates authorization and capture responses; it does not connect to banking rails, move customer funds, or confirm settlement.

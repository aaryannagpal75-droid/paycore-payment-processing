# PayCore — Simulated Payment Processing

PayCore is a beginner-friendly portfolio project demonstrating a provider-independent payment-processing module. It starts in **simulation mode**: no real cards, bank accounts, or customer funds are processed.

## First milestone

- FastAPI application with health and payment endpoints
- Payment domain with explicit lifecycle states
- Simulated provider adapter
- Idempotent payment creation
- In-memory repository for the first vertical slice
- Pytest coverage

PostgreSQL, a durable ledger, refunds, webhooks, an outbox, and reconciliation are planned follow-on milestones.

## Run locally

Requires Python 3.11 or newer.

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs for interactive API documentation.

## First payment

```bash
curl -X POST http://127.0.0.1:8000/payments \
  -H "Content-Type: application/json" \
  -d '{
    "merchant_id": "merchant-demo",
    "amount_minor": 10000,
    "currency": "GBP",
    "payment_method": "simulated_card",
    "idempotency_key": "order-1001"
  }'
```

The first version simulates authorization only. It does not claim to capture or settle real funds.

## Project structure

- `app/domain`: payment concepts and lifecycle rules
- `app/modules/payment_processing`: public interface and orchestration
- `app/modules/providers`: simulated provider adapter
- `app/api`: HTTP transport
- `tests`: automated behavior tests
- `docs`: architecture and decisions

## Financial safety notes

- Amounts are integer minor units, never floating-point values.
- A repeated merchant/idempotency-key pair returns the original payment.
- Reusing an idempotency key with different request data is rejected.
- Provider outcomes are kept distinct from capture and settlement.
- This is an educational simulation, not a production payment processor.

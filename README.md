# PayCore — Simulated Payment Processing

PayCore is a beginner-friendly portfolio project demonstrating a provider-independent payment-processing module. It runs in **simulation mode**: no real cards, bank accounts, or customer funds are processed.

## v0.2 capabilities

- FastAPI payment API with interactive OpenAPI documentation
- PostgreSQL persistence through async SQLAlchemy
- Alembic database migrations
- Simulated provider authorization and capture
- Durable merchant-scoped idempotency keys protected by a database unique constraint
- Explicit payment lifecycle: pending, authorized, capturing, captured, capture_failed, failed
- Persisted payment lifecycle events
- Automated API and persistence tests

## Run with Docker Compose

Requires Docker Desktop or Docker Engine with the Compose plugin.

```bash
docker compose up --build
```

The API container waits for PostgreSQL, applies Alembic migrations, and starts FastAPI.

- API: http://localhost:8000
- Interactive API docs: http://localhost:8000/docs
- Health check: http://localhost:8000/health

Stop the containers:

```bash
docker compose down
```

The named PostgreSQL volume preserves data between container restarts. To remove the local demo database as well:

```bash
docker compose down -v
```

## Create and capture a simulated payment

Create an authorization:

```bash
curl -X POST http://localhost:8000/payments \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: order-1001" \
  -d '{
    "merchant_id": "merchant-demo",
    "amount_minor": 10000,
    "currency": "GBP",
    "payment_method": "simulated_card",
    "idempotency_key": "order-1001"
  }'
```

Copy the returned `payment_id`, then capture it:

```bash
curl -X POST http://localhost:8000/payments/REPLACE_WITH_PAYMENT_ID/capture
```

A successful simulated capture returns `status: "captured"` and `captured_amount_minor: 10000`. Amounts use minor units: 10000 means GBP 100.00.

Retrieve the payment:

```bash
curl http://localhost:8000/payments/REPLACE_WITH_PAYMENT_ID
```

The simulated provider declines authorization amounts above 1,000,000 minor units to make a failure path easy to demonstrate. Its capture operation is deterministic and does not move money.

## Run tests locally

The test suite uses isolated SQLite databases so it does not need a local PostgreSQL server.

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
pytest -q
```

## Run without Docker

Start PostgreSQL separately, set `DATABASE_URL` to a SQLAlchemy async PostgreSQL URL, then run:

```bash
alembic upgrade head
uvicorn app.main:app --reload
```

Example URL:

```text
postgresql+asyncpg://paycore:paycore@localhost:5432/paycore
```

## Architecture

- `app/domain`: payment entities, states and lifecycle rules
- `app/modules/payment_processing`: public interface and orchestration
- `app/modules/providers`: provider seam and simulated adapter
- `app/infrastructure`: SQLAlchemy records, database engine and repository adapter
- `app/api`: HTTP transport
- `migrations`: Alembic schema migrations
- `tests`: automated API and persistence tests
- `docs`: architecture and lifecycle decisions

The public module stays independent of PostgreSQL and provider-specific details. The SQL repository and simulated provider are adapters behind internal seams.

## Capture semantics and limitations

Capture is currently a **single, full-amount operation**. The database atomically changes an authorized payment to `capturing` before calling the provider adapter. A second request cannot start another capture. A confirmed provider response moves it to `captured`; a definitive decline moves it to `capture_failed`.

If the provider call raises an exception, the payment remains `capturing`. That is intentional: the provider may have acted, so blindly retrying could duplicate a financial operation. Automated reconciliation and recovery of uncertain capture outcomes are not yet implemented.

## Financial safety notes

- Amounts are integer minor units, never floating-point values.
- Merchant/idempotency-key uniqueness is enforced by PostgreSQL.
- Reusing a key with a different request fingerprint is rejected.
- Authorization, capture and settlement are distinct concepts.
- This is an educational simulation, not a production payment processor.
- Authentication, merchant authorization, a ledger, refunds, webhooks, durable outbox processing, and production-grade recovery remain future work.

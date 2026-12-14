# PayCore — Simulated Payment Processing

PayCore is a beginner-friendly portfolio project demonstrating a provider-independent payment-processing platform. It runs in **simulation mode**: no real cards, bank accounts, or customer funds are processed.

## v0.3 capabilities

- FastAPI payment API with interactive OpenAPI documentation
- PostgreSQL persistence through async SQLAlchemy and Alembic migrations
- Simulated provider authorization and capture
- Durable merchant-scoped idempotency keys
- Explicit payment lifecycle and persisted payment events
- Double-entry ledger with a seeded chart of accounts
- Balanced debit/credit postings created atomically with successful capture
- Unique source references to prevent duplicate journal transactions
- Ledger lookup endpoint and automated API/persistence tests

## Run with Docker Compose

Requires Docker Desktop or Docker Engine with the Compose plugin.

```bash
git clone https://github.com/aaryannagpal75-droid/paycore-payment-processing.git
cd paycore-payment-processing
git checkout v0.3/double-entry-ledger
docker compose up --build
```

The API container waits for PostgreSQL, applies Alembic migrations, and starts FastAPI.

- API: http://localhost:8000
- Interactive API docs: http://localhost:8000/docs
- Health check: http://localhost:8000/health

If startup fails, inspect the API and database logs:

```bash
docker compose ps
docker compose logs --no-color --tail=100 api
docker compose logs --no-color --tail=100 db
```

Stop the containers:

```bash
docker compose down
```

The named PostgreSQL volume preserves data between restarts. To remove the local demo database as well:

```bash
docker compose down -v
```

## Create, capture and inspect a payment

Create a simulated authorization:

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

Inspect the accounting journal:

```bash
curl http://localhost:8000/payments/REPLACE_WITH_PAYMENT_ID/ledger
```

For a successful simulated capture of 10000 GBP minor units (£100.00), the journal contains:

| Account | Direction | Amount |
|---|---:|---:|
| Processor clearing (asset) | Debit | 10000 |
| Merchant payable (liability) | Credit | 10000 |

Debits and credits balance exactly. The ledger transaction and its two postings are committed in the same database transaction as the payment's captured state. A unique source reference prevents a second journal transaction for the same capture.

The simulator declines authorization amounts above 1,000,000 minor units to make a failure path easy to demonstrate. It does not move money.

## Run tests locally

The automated test suite uses isolated SQLite databases, so it does not need a local PostgreSQL server.

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
pytest -q
```

## Architecture

- `app/domain`: payment and ledger domain objects
- `app/modules/payment_processing`: public interface and orchestration
- `app/modules/providers`: provider protocol and simulated adapter
- `app/infrastructure`: SQLAlchemy records, repositories and account seeding
- `app/api`: HTTP transport
- `migrations`: versioned database schema
- `tests`: automated API and persistence tests
- `docs`: architecture, schema and accounting rules

The HTTP layer calls the Payment Processing interface. The module coordinates the provider and repository. PostgreSQL is an adapter detail rather than something the API layer knows about.

## Ledger and accounting rules

The v0.3 chart of accounts contains:

- `processor_clearing` — asset account representing funds due from the simulated processor
- `merchant_payable` — liability account representing funds owed to the merchant

A successful capture posts a debit to processor clearing and an equal credit to merchant payable. Payment authorization alone creates no journal posting. A declined or uncertain capture creates no ledger transaction. All amounts are integer minor units; the transaction records its currency.

The ledger is append-oriented: this version exposes no update or delete API for postings. It records a single full-amount capture; refunds, fees, settlement, partial capture, and reversing entries are future work. The database checks that journal header totals agree and that posting amounts and directions are valid; application validation verifies the actual posting lines sum to the declared balanced totals.

## Financial safety notes

- Authorization, capture and settlement are distinct concepts.
- Payment events record lifecycle history; ledger postings record accounting movements.
- The simulator does not process real payment credentials or move real funds.
- This is an educational portfolio project, not a production payment processor.
- Authentication, merchant authorization, a settlement workflow, refunds, webhooks, durable outbox delivery, and automatic recovery for uncertain provider outcomes are not implemented.

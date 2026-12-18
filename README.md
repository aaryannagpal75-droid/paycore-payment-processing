# PayCore — Simulated Payment Processing

![PayCore tests](https://github.com/aaryannagpal75-droid/paycore-payment-processing/actions/workflows/tests.yml/badge.svg?branch=main)

PayCore is an educational portfolio project demonstrating a provider-independent payment-processing backend. It runs entirely in **simulation mode**: it does not process real cards, bank accounts, or customer funds.

**Current portfolio milestone: v0.6**

## Project links

- [Interactive API documentation](https://paycore-api-production-48caf3a6.up.railway.app/docs)
- [API health endpoint](https://paycore-api-production-48caf3a6.up.railway.app/health)
- [Architecture](docs/architecture.md)
- [Payment lifecycle](docs/payment-lifecycle.md)
- [Database schema](docs/database-schema.md)
- [Reconciliation report guide and example](docs/reconciliation-report.md)

The hosted OpenAPI documentation and health endpoint are public. Payment and operations endpoints require a merchant Bearer API key. **No demo API key is published.**

## What it demonstrates

- **Payment API:** FastAPI endpoints for creating, retrieving, listing and capturing simulated payments.
- **Provider abstraction:** payment orchestration depends on a provider interface; the included provider is a deterministic simulator.
- **Idempotency:** durable idempotency keys are scoped to a merchant. A request fingerprint prevents a key from being reused with different payment input.
- **Merchant authentication:** high-entropy Bearer API keys are validated using SHA-256 hashes stored in configuration. The authenticated key determines the merchant identity; clients cannot choose a merchant by sending a request field.
- **Tenant isolation:** payment, event, ledger and reconciliation queries are scoped to the authenticated merchant.
- **Double-entry ledger:** a successful capture creates a debit to processor clearing and an equal credit to merchant payable. The captured payment state and journal entries commit in one database transaction.
- **Payment-to-ledger reconciliation:** the authenticated merchant can compare captured payments with their capture journals, inspect currency-level totals and variances, and review exceptions.
- **Persistence and migrations:** PostgreSQL, asynchronous SQLAlchemy sessions and Alembic migrations.
- **Automated checks:** pytest coverage and a GitHub Actions workflow that compiles Python, applies PostgreSQL migrations and runs the test suite.
- **Deployment:** the API and PostgreSQL database are hosted on Railway.

## Technology

Python · FastAPI · Pydantic · PostgreSQL · SQLAlchemy · Alembic · Docker Compose · Pytest · HTTPX · GitHub Actions · Railway

## Architecture at a glance

PayCore is a modular monolith. The HTTP layer handles transport and authentication, the Payment Processing module owns orchestration and lifecycle decisions, and infrastructure adapters handle persistence and the simulated provider.

~~~mermaid
flowchart LR
    Client["Merchant client"] --> API["FastAPI routes"]
    API --> Auth["Bearer API-key authentication"]
    Auth --> Core["Payment Processing module"]
    Core --> Provider["Simulated provider"]
    Core --> Repo["SQLAlchemy repository"]
    Repo --> DB[("PostgreSQL")]
    Auth --> Ops["Merchant-scoped operations"]
    Ops --> Repo
    Repo --> Ledger["Double-entry capture journals"]
    Repo --> Recon["Payment-to-ledger reconciliation"]
~~~

See [docs/architecture.md](docs/architecture.md) for the payment and capture flows, consistency boundaries and current limitations.

## Run locally

### Requirements

- Python 3.11 or newer
- Docker Desktop or Docker Engine with the Compose plugin

### 1. Clone the repository and configure a merchant key

~~~bash
git clone https://github.com/aaryannagpal75-droid/paycore-payment-processing.git
cd paycore-payment-processing
cp .env.example .env
python -m app.security.generate_api_key merchant-demo
~~~

On Windows PowerShell, use Copy-Item .env.example .env instead of cp.

The key-generation command displays a plaintext API key and a configuration entry containing its SHA-256 hash. Keep the plaintext key private. The configuration entry has this shape (use the actual hash printed by the command):

~~~json
[
  {
    "merchant_id": "merchant-demo",
    "key_hash": "replace_with_the_generated_64_character_sha256_hash"
  }
]
~~~

Put that entry in the PAYCORE_API_KEYS JSON array in your local .env file. Do not commit .env or paste a key into source code. To rotate a key, generate a replacement, add its hash, update your trusted caller, verify the new key, then remove the old hash. To revoke a key, remove its hash from configuration and restart the API.

### 2. Start the API and database

~~~bash
docker compose up --build
~~~

The API container applies Alembic migrations before starting FastAPI.

- API: http://localhost:8000
- Interactive docs: http://localhost:8000/docs
- Health check: http://localhost:8000/health

### 3. Create and capture a simulated payment

Set the plaintext key in your terminal session, not in the repository:

~~~bash
export PAYCORE_API_KEY='your-generated-plaintext-key'
~~~

PowerShell:

~~~powershell
$env:PAYCORE_API_KEY = "your-generated-plaintext-key"
~~~

Create an authorization:

~~~bash
curl -X POST http://localhost:8000/payments \
  -H "Authorization: Bearer $PAYCORE_API_KEY" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: order-1001" \
  -d '{
    "amount_minor": 10000,
    "currency": "GBP",
    "payment_method": "simulated_card",
    "idempotency_key": "order-1001"
  }'
~~~

Copy the returned payment ID and capture the payment:

~~~bash
curl -X POST http://localhost:8000/payments/REPLACE_WITH_PAYMENT_ID/capture \
  -H "Authorization: Bearer $PAYCORE_API_KEY"
~~~

Inspect the capture journal:

~~~bash
curl http://localhost:8000/payments/REPLACE_WITH_PAYMENT_ID/ledger \
  -H "Authorization: Bearer $PAYCORE_API_KEY"
~~~

A successful simulated capture of 10000 GBP minor units represents £100.00. The ledger records an equal debit and credit; it does not represent a real movement of funds.

## API surface

All payment and operations endpoints require:

~~~http
Authorization: Bearer <merchant-api-key>
~~~

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /health | API and database health check (public) |
| POST | /payments | Create and authorize a simulated payment |
| GET | /payments | List payments for the authenticated merchant |
| GET | /payments/{payment_id} | Retrieve a merchant-owned payment |
| POST | /payments/{payment_id}/capture | Capture an authorized payment |
| GET | /payments/{payment_id}/ledger | Retrieve the payment's capture journal |
| GET | /events | Paginated merchant-scoped lifecycle events |
| GET | /ledger/transactions | Paginated merchant-scoped journal feed |
| GET | /ledger/summary | Merchant-scoped account balances and balance check |
| GET | /reconciliation/report | Reconcile captured payments against capture journals |

The /docs and OpenAPI schema are public for exploration. Protected endpoints require a valid merchant API key configured by the operator. See [docs/reconciliation-report.md](docs/reconciliation-report.md) for the response structure and a fictional example.

## Run the automated tests

The tests use isolated SQLite databases and test-only credentials:

~~~bash
python -m venv .venv

# macOS / Linux
source .venv/bin/activate

# Windows PowerShell
.venv\Scripts\Activate.ps1

pip install -r requirements.txt
pytest -q
~~~

The GitHub Actions workflow additionally checks Python compilation and verifies the Alembic migrations against PostgreSQL before running pytest.

## Security and scope

- This is an **educational simulator**, not a production payment processor.
- It does not process real payment credentials, cards, bank accounts or customer funds. Do not submit real customer or payment information.
- API keys are long-lived Bearer credentials. Store them in a trusted server-side environment, use HTTPS outside local development, and rotate or revoke hashes through configuration.
- Key provisioning is configuration-based; there is no merchant administration API or self-service key-management console.
- Rate limiting, per-key permissions, administrative audit trails and automated secret-manager integration are not implemented.
- Full refunds, reversals, partial capture, fees, settlement, provider webhooks, transactional outbox delivery and automated recovery for uncertain provider outcomes are outside the current milestone.
- The reconciliation endpoint compares PayCore's own captured-payment records with PayCore's local ledger journals. It is not an external processor statement reconciliation or settlement system.
- No PCI DSS or production-readiness claim is made.

## Repository layout

- app/domain — payment and ledger domain objects
- app/modules/payment_processing — payment orchestration and public interface
- app/modules/providers — provider protocol and simulated adapter
- app/infrastructure — SQLAlchemy models, repositories and account seeding
- app/security — API-key loading, authentication and key generation
- app/api — HTTP routes and merchant-scoped operations reporting
- migrations — versioned database schema
- tests — automated API, authentication, isolation and reconciliation tests
- docs — architecture, lifecycle, schema and reconciliation notes

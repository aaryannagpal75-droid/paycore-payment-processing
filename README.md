# PayCore — Simulated Payment Processing

PayCore is an educational portfolio project demonstrating a provider-independent payment-processing platform. It runs in **simulation mode**: no real cards, bank accounts, or customer funds are processed.

## v0.5 capabilities

- FastAPI payment API with interactive OpenAPI documentation
- PostgreSQL persistence through async SQLAlchemy and Alembic migrations
- Simulated provider authorization and capture
- Durable, merchant-scoped idempotency keys
- Double-entry ledger with balanced debit/credit postings
- Paginated payment, event and ledger feeds
- Merchant API-key authentication using HTTP Bearer tokens
- SHA-256 hashes stored in configuration; raw API keys are shown only once
- Merchant identity is derived from the API key, never from a request body
- Payment, event and ledger queries scoped to the authenticated merchant
- Authentication fails closed when no API keys are configured
- Automated authentication, isolation, persistence and ledger tests

## Security model

Every payment and operations endpoint requires:

`Authorization: Bearer <merchant-api-key>`

The `/health`, `/docs` and OpenAPI schema endpoints remain public. All other payment and financial-data endpoints require a valid key.

PayCore generates high-entropy API keys and stores only their SHA-256 hashes in the `PAYCORE_API_KEYS` environment variable. Each entry maps a key hash to one merchant:

```json
[
  {
    "merchant_id": "merchant-demo",
    "key_hash": "paste_the_64_character_sha256_hash_here"
  }
]
```

The API derives the merchant identity from the authenticated key. The payment creation request must **not** contain a `merchant_id`; attempting to supply one is rejected.

### Generate a local merchant key

From the repository root, run:

```bash
python -m app.security.generate_api_key merchant-demo
```

The command displays:
1. A new plaintext API key. Copy and store it securely; PayCore cannot recover it later.
2. A JSON entry containing the merchant ID and SHA-256 hash. Put this entry inside the `PAYCORE_API_KEYS` array in your local `.env` file.

For example, after generating a key, your local `.env` contains:

```dotenv
PAYCORE_API_KEYS='[{"merchant_id":"merchant-demo","key_hash":"paste_generated_hash_here"}]'
```

For multiple merchants, add one object per key to the same JSON array. Never commit `.env`, paste the plaintext key into GitHub, or put a private key in Wix/browser JavaScript.

### Rotate or revoke a key

- **Rotate:** generate a new key for the merchant and add its hash to the array. Update any trusted server-side caller to use the new plaintext key. Once verified, remove the old hash.
- **Revoke:** remove the key's hash from the array and restart the API. Requests using that key will then receive `401 Unauthorized`.
- During a planned rotation, both keys can be present briefly. Keep this overlap as short as practical.

Key provisioning and revocation are intentionally configuration-based in this milestone. There is no public endpoint for creating, listing or revoking keys.

## Run locally with Docker Compose

Requires Docker Desktop or Docker Engine with the Compose plugin.

Clone the repository and prepare the local environment:

```bash
git clone https://github.com/aaryannagpal75-droid/paycore-payment-processing.git
cd paycore-payment-processing
cp .env.example .env
python -m app.security.generate_api_key merchant-demo
```

Paste the generated hash entry into the `PAYCORE_API_KEYS` array in `.env`. Keep the plaintext key somewhere private for your API requests.

On Windows PowerShell, use `Copy-Item .env.example .env` instead of `cp`.

Start the API and PostgreSQL:

```bash
docker compose up --build
```

The API container waits for PostgreSQL, applies Alembic migrations, and starts FastAPI.

- API: http://localhost:8000
- Interactive API docs: http://localhost:8000/docs
- Health check: http://localhost:8000/health

The health check does not require an API key. Payment and operations endpoints do.

### Make an authenticated payment request

Set the plaintext key you generated in your terminal session (do not put it in source code):

```bash
export PAYCORE_API_KEY='paste_the_plaintext_key_here'
```

On Windows PowerShell:

```powershell
$env:PAYCORE_API_KEY = "paste_the_plaintext_key_here"
```

Create a simulated authorization. Notice that the request does not include a merchant ID; PayCore obtains it from the key.

```bash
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
```

Copy the returned `payment_id`, then capture it:

```bash
curl -X POST http://localhost:8000/payments/REPLACE_WITH_PAYMENT_ID/capture \
  -H "Authorization: Bearer $PAYCORE_API_KEY"
```

Inspect the accounting journal:

```bash
curl http://localhost:8000/payments/REPLACE_WITH_PAYMENT_ID/ledger \
  -H "Authorization: Bearer $PAYCORE_API_KEY"
```

The operations endpoints use the same Bearer header:

- `GET /payments?limit=50&offset=0`
- `GET /events?limit=100&offset=0`
- `GET /ledger/transactions?limit=100&offset=0`
- `GET /ledger/summary`

### Troubleshooting local startup

```bash
docker compose ps
docker compose logs --no-color --tail=100 api
docker compose logs --no-color --tail=100 db
```

Stop the containers with `docker compose down`. The named PostgreSQL volume preserves data between restarts. To remove the local demo database as well, use `docker compose down -v`.

## Run tests locally

The automated test suite uses isolated SQLite databases, so it does not need a local PostgreSQL server or a configured API key:

```bash
python -m venv .venv
# Windows PowerShell:
.venv\\Scripts\\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
pytest -q
```

The tests inject test-only key hashes. No real API keys are required.

## API endpoints

| Method | Endpoint | Purpose | Authentication |
|---|---|---|---|
| GET | `/health` | API and database connectivity | Public |
| POST | `/payments` | Create and authorize a simulated payment | Bearer key |
| GET | `/payments` | Paginated payments for the key's merchant | Bearer key |
| GET | `/payments/{payment_id}` | Retrieve one merchant-owned payment | Bearer key |
| POST | `/payments/{payment_id}/capture` | Capture an authorized merchant-owned payment | Bearer key |
| GET | `/payments/{payment_id}/ledger` | Retrieve that payment's capture journal | Bearer key |
| GET | `/events` | Merchant-scoped lifecycle event history | Bearer key |
| GET | `/ledger/transactions` | Merchant-scoped journal feed | Bearer key |
| GET | `/ledger/summary` | Merchant-scoped account balances and balance check | Bearer key |

Interactive request and response schemas are available at `/docs`.

## Ledger and accounting rules

The chart of accounts contains:

- `processor_clearing` — asset account representing funds due from the simulated processor
- `merchant_payable` — liability account representing funds owed to the merchant

A successful capture posts a debit to processor clearing and an equal credit to merchant payable. For a successful simulated capture of 10000 GBP minor units (£100.00), the journal is:

| Account | Direction | Amount |
|---|---:|---:|
| Processor clearing (asset) | Debit | 10000 |
| Merchant payable (liability) | Credit | 10000 |

The ledger transaction and its two postings commit in the same database transaction as the captured payment state. Reports keep currencies separate and are filtered to the authenticated merchant.

## Architecture

- `app/domain`: payment and ledger domain objects
- `app/modules/payment_processing`: payment orchestration and public interface
- `app/modules/providers`: provider protocol and simulated adapter
- `app/infrastructure`: SQLAlchemy records, repositories and account seeding
- `app/security`: API key loading, authentication and key generation
- `app/api`: HTTP transport and merchant-scoped operations reporting
- `migrations`: versioned database schema
- `tests`: automated API, authentication and tenant-isolation tests

The HTTP layer calls the Payment Processing interface. The module coordinates the provider and repository. PostgreSQL is an adapter detail rather than something the API layer knows about.

## Security limitations

- This milestone uses configuration-based API key management, not a full merchant administration console.
- API keys are long-lived bearer credentials; store them securely, use HTTPS outside local development, and rotate or revoke compromised keys promptly.
- Rate limiting, per-key permissions, audit trails for key administration and automated secret-manager integration are not implemented.
- The Wix dashboard remains a browser-based demonstration. Do not put a merchant API key in its JavaScript or local storage. A future connected dashboard needs a trusted server-side integration or a proper user-authentication flow.
- The simulator does not process real payment credentials or move real funds.
- PayCore is an educational portfolio project, not a production payment processor. Refunds, fees, settlement, partial capture, webhooks, an outbox and automated recovery for uncertain provider outcomes are future work.
- Do not send real customer or payment details to this project.

Hosting is deliberately outside this v0.5 milestone. The project can be developed and tested locally without deploying any cloud resources.

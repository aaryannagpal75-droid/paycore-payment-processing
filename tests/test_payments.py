import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client(tmp_path):
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'paycore-test.db'}"
    app = create_app(database_url, auto_create_schema=True)
    with TestClient(app) as test_client:
        yield test_client


def create_authorized_payment(client, key="order-test-1", amount=10000):
    response = client.post(
        "/payments",
        json={
            "merchant_id": "merchant-demo",
            "amount_minor": amount,
            "currency": "GBP",
            "payment_method": "simulated_card",
            "idempotency_key": key,
        },
    )
    assert response.status_code == 201
    return response.json()


def test_health_endpoint(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"
    assert response.json()["version"] == "0.3.0"


def test_create_payment_is_authorized(client):
    payment = create_authorized_payment(client)
    assert payment["status"] == "authorized"
    assert payment["amount_minor"] == 10000
    assert payment["currency"] == "GBP"


def test_same_idempotency_key_returns_same_payment(client):
    first = create_authorized_payment(client, key="order-idempotent-1", amount=2500)
    second = create_authorized_payment(client, key="order-idempotent-1", amount=2500)
    assert first["payment_id"] == second["payment_id"]


def test_same_key_with_different_amount_conflicts(client):
    create_authorized_payment(client, key="order-conflict-1", amount=2500)
    response = client.post(
        "/payments",
        json={
            "merchant_id": "merchant-demo",
            "amount_minor": 5000,
            "currency": "GBP",
            "payment_method": "simulated_card",
            "idempotency_key": "order-conflict-1",
        },
    )
    assert response.status_code == 409


def test_simulator_declines_over_limit(client):
    payment = create_authorized_payment(
        client, key="order-decline-1", amount=1_000_001
    )
    assert payment["status"] == "failed"


def test_capture_creates_balanced_ledger_transaction(client):
    payment = create_authorized_payment(client, key="order-capture-ledger-1")
    capture = client.post(f"/payments/{payment['payment_id']}/capture")
    assert capture.status_code == 200
    assert capture.json()["status"] == "captured"

    response = client.get(f"/payments/{payment['payment_id']}/ledger")
    assert response.status_code == 200
    ledger = response.json()

    assert ledger["reference_type"] == "payment_capture"
    assert ledger["reference_id"] == payment["payment_id"]
    assert ledger["currency"] == "GBP"
    assert ledger["debit_total_minor"] == 10000
    assert ledger["credit_total_minor"] == 10000
    assert ledger["is_balanced"] is True
    assert len(ledger["postings"]) == 2

    debit = next(item for item in ledger["postings"] if item["direction"] == "debit")
    credit = next(item for item in ledger["postings"] if item["direction"] == "credit")
    assert debit["account_code"] == "processor_clearing"
    assert debit["account_type"] == "asset"
    assert debit["amount_minor"] == 10000
    assert credit["account_code"] == "merchant_payable"
    assert credit["account_type"] == "liability"
    assert credit["amount_minor"] == 10000


def test_ledger_is_not_created_before_successful_capture(client):
    payment = create_authorized_payment(client, key="order-ledger-not-yet-1")
    response = client.get(f"/payments/{payment['payment_id']}/ledger")
    assert response.status_code == 409


def test_declined_payment_does_not_have_ledger_postings(client):
    payment = create_authorized_payment(
        client, key="order-declined-ledger-1", amount=1_000_001
    )
    response = client.get(f"/payments/{payment['payment_id']}/ledger")
    assert response.status_code == 409


def test_payment_cannot_be_captured_twice_or_post_twice(client):
    payment = create_authorized_payment(client, key="order-double-capture-1")
    first = client.post(f"/payments/{payment['payment_id']}/capture")
    second = client.post(f"/payments/{payment['payment_id']}/capture")

    assert first.status_code == 200
    assert second.status_code == 409

    ledger = client.get(f"/payments/{payment['payment_id']}/ledger")
    assert ledger.status_code == 200
    assert ledger.json()["is_balanced"] is True


def test_failed_payment_cannot_be_captured(client):
    payment = create_authorized_payment(
        client, key="order-failed-capture-1", amount=1_000_001
    )
    response = client.post(f"/payments/{payment['payment_id']}/capture")
    assert response.status_code == 409


def test_payment_survives_application_restart(tmp_path):
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'persistent.db'}"
    first_app = create_app(database_url, auto_create_schema=True)

    with TestClient(first_app) as first_client:
        payment = create_authorized_payment(
            first_client, key="order-persist-1", amount=3200
        )
        payment_id = payment["payment_id"]
        capture = first_client.post(f"/payments/{payment_id}/capture")
        assert capture.status_code == 200

    second_app = create_app(database_url, auto_create_schema=True)
    with TestClient(second_app) as second_client:
        response = second_client.get(f"/payments/{payment_id}")
        ledger = second_client.get(f"/payments/{payment_id}/ledger")

    assert response.status_code == 200
    assert response.json()["status"] == "captured"
    assert ledger.status_code == 200
    assert ledger.json()["debit_total_minor"] == 3200
    assert ledger.json()["credit_total_minor"] == 3200


def test_unknown_payment_capture_returns_404(client):
    import uuid

    response = client.post(f"/payments/{uuid.uuid4()}/capture")
    assert response.status_code == 404

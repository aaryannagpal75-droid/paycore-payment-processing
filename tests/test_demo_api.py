import hashlib

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


DEMO_TEST_KEY = "pc_live_test_merchant_demo_key"
OTHER_TEST_KEY = "pc_live_test_merchant_other_key"
API_KEY_REGISTRY = {
    hashlib.sha256(DEMO_TEST_KEY.encode()).hexdigest(): "merchant-demo",
    hashlib.sha256(OTHER_TEST_KEY.encode()).hexdigest(): "merchant-other",
}
OTHER_HEADERS = {"Authorization": f"Bearer {OTHER_TEST_KEY}"}


@pytest.fixture
def client(tmp_path):
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'demo-test.db'}"
    app = create_app(
        database_url, auto_create_schema=True, api_key_registry=API_KEY_REGISTRY
    )
    with TestClient(app) as test_client:
        yield test_client


def test_public_demo_payment_lifecycle_is_persisted_and_reconciled(client):
    created = client.post(
        "/demo/payments",
        json={
            "amount_minor": 2500,
            "currency": "GBP",
            "payment_method": "simulated_card",
            "idempotency_key": "public-demo-lifecycle-1",
        },
    )
    assert created.status_code == 201
    payment = created.json()
    assert payment["merchant_id"] == "merchant-public-demo"
    assert payment["status"] == "authorized"

    listed = client.get("/demo/payments")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["payment_id"] == payment["payment_id"]

    captured = client.post(f"/demo/payments/{payment['payment_id']}/capture")
    assert captured.status_code == 200
    assert captured.json()["status"] == "captured"

    ledger = client.get(f"/demo/payments/{payment['payment_id']}/ledger")
    assert ledger.status_code == 200
    assert ledger.json()["is_balanced"] is True
    assert ledger.json()["debit_total_minor"] == 2500
    assert ledger.json()["credit_total_minor"] == 2500

    report = client.get("/demo/reconciliation/report")
    assert report.status_code == 200
    assert report.json()["is_reconciled"] is True
    assert report.json()["matched_payment_count"] == 1


def test_public_demo_rejects_amounts_over_demo_limit(client):
    response = client.post(
        "/demo/payments",
        json={
            "amount_minor": 100001,
            "currency": "GBP",
            "payment_method": "simulated_card",
            "idempotency_key": "public-demo-over-limit-1",
        },
    )
    assert response.status_code == 422


def test_public_demo_cannot_read_another_merchant_payment(client):
    created = client.post(
        "/payments",
        headers=OTHER_HEADERS,
        json={
            "amount_minor": 5000,
            "currency": "GBP",
            "payment_method": "simulated_card",
            "idempotency_key": "other-merchant-private-1",
        },
    )
    assert created.status_code == 201

    response = client.get(f"/demo/payments/{created.json()['payment_id']}")
    assert response.status_code == 404

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_create_payment_is_authorized():
    response = client.post(
        "/payments",
        json={
            "merchant_id": "merchant-demo",
            "amount_minor": 10000,
            "currency": "GBP",
            "payment_method": "simulated_card",
            "idempotency_key": "order-test-1",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "authorized"
    assert body["amount_minor"] == 10000
    assert body["currency"] == "GBP"


def test_same_idempotency_key_returns_same_payment():
    payload = {
        "merchant_id": "merchant-demo",
        "amount_minor": 2500,
        "currency": "GBP",
        "payment_method": "simulated_card",
        "idempotency_key": "order-idempotent-1",
    }
    first = client.post("/payments", json=payload)
    second = client.post("/payments", json=payload)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["payment_id"] == second.json()["payment_id"]


def test_same_key_with_different_amount_conflicts():
    base = {
        "merchant_id": "merchant-demo",
        "amount_minor": 2500,
        "currency": "GBP",
        "payment_method": "simulated_card",
        "idempotency_key": "order-conflict-1",
    }
    changed = {**base, "amount_minor": 5000}

    assert client.post("/payments", json=base).status_code == 201
    assert client.post("/payments", json=changed).status_code == 409


def test_simulator_declines_over_limit():
    response = client.post(
        "/payments",
        json={
            "merchant_id": "merchant-demo",
            "amount_minor": 1000001,
            "currency": "GBP",
            "payment_method": "simulated_card",
            "idempotency_key": "order-decline-1",
        },
    )
    assert response.status_code == 201
    assert response.json()["status"] == "failed"

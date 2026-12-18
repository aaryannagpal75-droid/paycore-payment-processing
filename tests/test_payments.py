import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.security.api_keys import load_api_key_registry


DEMO_API_KEY = "pc_live_test_merchant_demo_key"
OTHER_API_KEY = "pc_live_test_merchant_other_key"
API_KEY_REGISTRY = {
    hashlib.sha256(DEMO_API_KEY.encode()).hexdigest(): "merchant-demo",
    hashlib.sha256(OTHER_API_KEY.encode()).hexdigest(): "merchant-other",
}
OTHER_HEADERS = {"Authorization": f"Bearer {OTHER_API_KEY}"}


@pytest.fixture
def client(tmp_path):
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'paycore-test.db'}"
    app = create_app(
        database_url, auto_create_schema=True, api_key_registry=API_KEY_REGISTRY
    )
    with TestClient(
        app, headers={"Authorization": f"Bearer {DEMO_API_KEY}"}
    ) as test_client:
        yield test_client


def create_authorized_payment(client, key="order-test-1", amount=10000):
    response = client.post(
        "/payments",
        json={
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
    assert response.json()["version"] == "0.5.0"
    assert response.json()["database"] == "connected"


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
    first_app = create_app(
        database_url, auto_create_schema=True, api_key_registry=API_KEY_REGISTRY
    )

    with TestClient(
        first_app, headers={"Authorization": f"Bearer {DEMO_API_KEY}"}
    ) as first_client:
        payment = create_authorized_payment(
            first_client, key="order-persist-1", amount=3200
        )
        payment_id = payment["payment_id"]
        capture = first_client.post(f"/payments/{payment_id}/capture")
        assert capture.status_code == 200

    second_app = create_app(
        database_url, auto_create_schema=True, api_key_registry=API_KEY_REGISTRY
    )
    with TestClient(
        second_app, headers={"Authorization": f"Bearer {DEMO_API_KEY}"}
    ) as second_client:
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



def test_payment_list_is_paginated_and_newest_first(client):
    first = create_authorized_payment(client, key="list-order-1", amount=1000)
    second = create_authorized_payment(client, key="list-order-2", amount=2000)

    response = client.get("/payments?limit=1&offset=0")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert body["limit"] == 1
    assert len(body["items"]) == 1
    assert body["items"][0]["payment_id"] == second["payment_id"]


def test_event_history_returns_persisted_lifecycle_events(client):
    payment = create_authorized_payment(client, key="events-order-1")
    capture = client.post(f"/payments/{payment['payment_id']}/capture")
    assert capture.status_code == 200

    response = client.get("/events?limit=20")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] >= 4
    event_types = [item["event_type"] for item in body["items"]]
    assert "payment.created" in event_types
    assert "payment.authorized" in event_types
    assert "payment.capturing" in event_types
    assert "payment.captured" in event_types
    assert all("event_id" in item and "payment_id" in item for item in body["items"])


def test_ledger_transaction_feed_and_currency_summary(client):
    payment = create_authorized_payment(
        client, key="ledger-feed-order-1", amount=4250
    )
    capture = client.post(f"/payments/{payment['payment_id']}/capture")
    assert capture.status_code == 200

    transactions = client.get("/ledger/transactions?limit=10")
    assert transactions.status_code == 200
    assert transactions.json()["total"] == 1
    assert transactions.json()["items"][0]["reference_id"] == payment["payment_id"]
    assert transactions.json()["items"][0]["is_balanced"] is True

    summary = client.get("/ledger/summary")
    assert summary.status_code == 200
    report = summary.json()
    assert report["is_balanced"] is True
    assert report["currency_totals"] == [{
        "currency": "GBP",
        "debit_total_minor": 4250,
        "credit_total_minor": 4250,
        "is_balanced": True,
    }]
    clearing = next(
        item for item in report["accounts"]
        if item["account_code"] == "processor_clearing"
    )
    assert clearing["net_balance_minor"] == 4250


def test_payments_list_rejects_oversized_page(client):
    response = client.get("/payments?limit=101")
    assert response.status_code == 422

def test_protected_routes_reject_missing_api_key(client):
    response = client.get("/payments", headers={"Authorization": ""})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_protected_routes_reject_invalid_api_key(client):
    response = client.get(
        "/ledger/summary",
        headers={"Authorization": "Bearer pc_live_not_a_valid_key"},
    )
    assert response.status_code == 401


def test_authentication_fails_closed_when_no_keys_are_configured(tmp_path):
    database_url = f"sqlite+aiosqlite:///{tmp_path / 'unconfigured.db'}"
    app = create_app(database_url, auto_create_schema=True, api_key_registry={})
    with TestClient(app) as unconfigured_client:
        assert unconfigured_client.get("/health").status_code == 200
        response = unconfigured_client.get("/payments")
    assert response.status_code == 503


def test_request_cannot_supply_its_own_merchant_id(client):
    response = client.post(
        "/payments",
        json={
            "merchant_id": "merchant-other",
            "amount_minor": 1000,
            "currency": "GBP",
            "payment_method": "simulated_card",
            "idempotency_key": "spoof-merchant-1",
        },
    )
    assert response.status_code == 422


def test_payment_lookup_and_capture_are_merchant_scoped(client):
    demo_payment = create_authorized_payment(
        client, key="merchant-scope-demo-1", amount=1100
    )
    other_response = client.post(
        "/payments",
        headers=OTHER_HEADERS,
        json={
            "amount_minor": 2200,
            "currency": "GBP",
            "payment_method": "simulated_card",
            "idempotency_key": "merchant-scope-other-1",
        },
    )
    assert other_response.status_code == 201
    other_payment = other_response.json()

    demo_list = client.get("/payments")
    other_list = client.get("/payments", headers=OTHER_HEADERS)
    assert demo_list.json()["total"] == 1
    assert demo_list.json()["items"][0]["merchant_id"] == "merchant-demo"
    assert other_list.json()["total"] == 1
    assert other_list.json()["items"][0]["merchant_id"] == "merchant-other"

    assert client.get(f"/payments/{other_payment['payment_id']}").status_code == 404
    assert client.post(
        f"/payments/{other_payment['payment_id']}/capture"
    ).status_code == 404
    assert client.get(
        f"/payments/{other_payment['payment_id']}/ledger"
    ).status_code == 404

    other_capture = client.post(
        f"/payments/{other_payment['payment_id']}/capture",
        headers=OTHER_HEADERS,
    )
    assert other_capture.status_code == 200
    assert other_capture.json()["status"] == "captured"
    assert client.get(
        f"/payments/{other_payment['payment_id']}/ledger",
        headers=OTHER_HEADERS,
    ).status_code == 200
    assert client.get(f"/payments/{demo_payment['payment_id']}").status_code == 200


def test_events_and_ledger_reports_are_merchant_scoped(client):
    demo_payment = create_authorized_payment(
        client, key="merchant-report-demo-1", amount=1300
    )
    assert client.post(
        f"/payments/{demo_payment['payment_id']}/capture"
    ).status_code == 200

    other_created = client.post(
        "/payments",
        headers=OTHER_HEADERS,
        json={
            "amount_minor": 8700,
            "currency": "GBP",
            "payment_method": "simulated_card",
            "idempotency_key": "merchant-report-other-1",
        },
    )
    assert other_created.status_code == 201
    other_payment_id = other_created.json()["payment_id"]
    assert client.post(
        f"/payments/{other_payment_id}/capture", headers=OTHER_HEADERS
    ).status_code == 200

    demo_events = client.get("/events?limit=20")
    other_events = client.get("/events?limit=20", headers=OTHER_HEADERS)
    assert demo_events.json()["total"] == 4
    assert other_events.json()["total"] == 4
    assert all(
        item["payment_id"] == demo_payment["payment_id"]
        for item in demo_events.json()["items"]
    )
    assert all(
        item["payment_id"] == other_payment_id
        for item in other_events.json()["items"]
    )

    demo_transactions = client.get("/ledger/transactions")
    other_transactions = client.get(
        "/ledger/transactions", headers=OTHER_HEADERS
    )
    assert demo_transactions.json()["total"] == 1
    assert other_transactions.json()["total"] == 1
    assert demo_transactions.json()["items"][0]["reference_id"] == demo_payment["payment_id"]
    assert other_transactions.json()["items"][0]["reference_id"] == other_payment_id

    demo_summary = client.get("/ledger/summary").json()
    other_summary = client.get("/ledger/summary", headers=OTHER_HEADERS).json()
    assert demo_summary["currency_totals"][0]["debit_total_minor"] == 1300
    assert other_summary["currency_totals"][0]["debit_total_minor"] == 8700
    assert demo_summary["currency_totals"][0]["credit_total_minor"] == 1300
    assert other_summary["currency_totals"][0]["credit_total_minor"] == 8700



def test_reconciliation_report_matches_captured_payments_to_ledger(client):
    captured = create_authorized_payment(
        client, key="reconcile-captured-1", amount=12500
    )
    pending = create_authorized_payment(
        client, key="reconcile-authorized-1", amount=3200
    )
    assert client.post(f"/payments/{captured['payment_id']}/capture").status_code == 200

    response = client.get("/reconciliation/report")

    assert response.status_code == 200
    report = response.json()
    assert report["is_reconciled"] is True
    assert report["captured_payment_count"] == 1
    assert report["ledger_transaction_count"] == 1
    assert report["matched_payment_count"] == 1
    assert report["exception_count"] == 0
    assert report["exceptions"] == []
    assert report["currency_totals"] == [
        {
            "currency": "GBP",
            "captured_payment_total_minor": 12500,
            "ledger_debit_total_minor": 12500,
            "ledger_credit_total_minor": 12500,
            "debit_variance_minor": 0,
            "credit_variance_minor": 0,
            "is_balanced": True,
            "is_reconciled": True,
        }
    ]
    assert pending["status"] == "authorized"


def test_reconciliation_report_is_merchant_scoped(client):
    demo = create_authorized_payment(
        client, key="reconcile-merchant-demo-1", amount=1300
    )
    other_response = client.post(
        "/payments",
        headers=OTHER_HEADERS,
        json={
            "amount_minor": 8700,
            "currency": "GBP",
            "payment_method": "simulated_card",
            "idempotency_key": "reconcile-merchant-other-1",
        },
    )
    assert other_response.status_code == 201
    other = other_response.json()

    assert client.post(f"/payments/{demo['payment_id']}/capture").status_code == 200
    assert client.post(
        f"/payments/{other['payment_id']}/capture",
        headers=OTHER_HEADERS,
    ).status_code == 200

    demo_report = client.get("/reconciliation/report").json()
    other_report = client.get(
        "/reconciliation/report", headers=OTHER_HEADERS
    ).json()

    assert demo_report["is_reconciled"] is True
    assert other_report["is_reconciled"] is True
    assert demo_report["captured_payment_count"] == 1
    assert other_report["captured_payment_count"] == 1
    assert demo_report["currency_totals"][0]["captured_payment_total_minor"] == 1300
    assert other_report["currency_totals"][0]["captured_payment_total_minor"] == 8700


def test_reconciliation_report_requires_merchant_authentication(client):
    response = client.get(
        "/reconciliation/report",
        headers={"Authorization": ""},
    )
    assert response.status_code == 401

def test_api_key_registry_loads_only_hashes():
    key_hash = hashlib.sha256(DEMO_API_KEY.encode()).hexdigest()
    registry = load_api_key_registry(
        json.dumps([{"merchant_id": "merchant-demo", "key_hash": key_hash}])
    )
    assert registry == {key_hash: "merchant-demo"}


def test_api_key_registry_rejects_malformed_hashes():
    with pytest.raises(RuntimeError, match="invalid key_hash"):
        load_api_key_registry(
            json.dumps([{"merchant_id": "merchant-demo", "key_hash": "plaintext-key"}])
        )


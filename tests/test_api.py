"""Integration tests for the customer retention HTTP API."""

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from customer_retention_automation.api.app import app
from customer_retention_automation.api.config import (
    churn_simulation_database,
)
from customer_retention_automation.simulation.batch import (
    evaluate_customer_batch,
)


@pytest.fixture(autouse=True)
def disable_api_authentication(monkeypatch):
    """Run existing API tests independently of local API credentials."""
    monkeypatch.delenv("RETENTION_API_KEY", raising=False)


@pytest.fixture
def client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> TestClient:
    """Create an isolated customer and retention database."""
    customers = tmp_path / "customers.sqlite"
    retention = tmp_path / "retention.sqlite"

    with sqlite3.connect(customers) as connection:
        connection.execute(
            """
            CREATE TABLE customers (
                customerID TEXT PRIMARY KEY,
                churn_probability REAL NOT NULL
            )
            """
        )
        connection.executemany(
            """
            INSERT INTO customers VALUES (?, ?)
            """,
            [
                ("synthetic-0001", 0.9),
                ("synthetic-0002", 0.4),
            ],
        )

    evaluate_customer_batch(
        customer_database=customers,
        retention_database=retention,
        round_id="day-000",
        simulation_day=0,
        with_churn=True,
    )

    monkeypatch.setenv(
        "CHURN_SIM_DATABASE",
        str(retention),
    )

    return TestClient(app)


def test_health(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_simulation_overview(client: TestClient) -> None:
    response = client.get("/retention/churn-simulation/overview")

    assert response.status_code == 200

    data = response.json()

    assert data["population"] == 2
    assert data["active_customers"] == 2
    assert data["churned_customers"] == 0
    assert len(data["rounds"]) == 1


def test_round_customers(client: TestClient) -> None:
    response = client.get("/retention/churn-simulation/rounds/day-000/customers")

    assert response.status_code == 200
    assert response.json()["count"] == 2


def test_unknown_round(client: TestClient) -> None:
    response = client.get("/retention/churn-simulation/rounds/missing/customers")

    assert response.status_code == 404


def test_customer_history(client: TestClient) -> None:
    response = client.get("/retention/churn-simulation/customers/synthetic-0001")

    assert response.status_code == 200

    data = response.json()

    assert data["customer_id"] == "synthetic-0001"
    assert data["count"] == 1
    assert data["status"] == "active"


def test_unknown_customer(client: TestClient) -> None:
    response = client.get("/retention/churn-simulation/customers/missing")

    assert response.status_code == 404


def test_create_and_retrieve_case(client: TestClient) -> None:
    evaluations = client.get(
        "/retention/churn-simulation/rounds/day-000/customers"
    ).json()["customers"]

    customer = evaluations[0]

    payload = {
        "round_id": customer["round_id"],
        "customer_id": customer["customer_id"],
        "action": customer["action"],
    }

    response = client.post(
        "/retention/round-cases",
        json=payload,
    )

    assert response.status_code == 201

    case = response.json()
    case_id = case["case_id"]

    assert case["customer_id"] == customer["customer_id"]
    assert case["action"] == customer["action"]

    lookup = client.get(f"/retention/round-cases/{case_id}")

    assert lookup.status_code == 200
    assert lookup.json()["case_id"] == case_id


def test_duplicate_case_returns_existing_case(
    client: TestClient,
) -> None:
    customer = client.get(
        "/retention/churn-simulation/rounds/day-000/customers"
    ).json()["customers"][0]

    payload = {
        "round_id": customer["round_id"],
        "customer_id": customer["customer_id"],
        "action": customer["action"],
    }

    first = client.post(
        "/retention/round-cases",
        json=payload,
    )
    second = client.post(
        "/retention/round-cases",
        json=payload,
    )

    assert first.status_code == 201
    assert second.status_code == 200

    first_case = first.json()
    second_case = second.json()

    assert first_case.pop("created_now") is True
    assert second_case.pop("created_now") is False
    assert first_case == second_case

    response = client.get("/retention/round-cases")

    assert response.status_code == 200
    assert response.json()["count"] == 1


def test_unknown_case_returns_404(client: TestClient) -> None:
    response = client.get("/retention/round-cases/missing")

    assert response.status_code == 404


def test_invalid_case_action_returns_422(
    client: TestClient,
) -> None:
    response = client.post(
        "/retention/round-cases",
        json={
            "round_id": "day-000",
            "customer_id": "synthetic-0001",
            "action": "invalid_action",
        },
    )

    assert response.status_code == 422


def test_initial_email_outbox_empty(
    client: TestClient,
) -> None:
    response = client.get("/retention/round-email-jobs")

    assert response.status_code == 200
    assert response.json()["count"] == 0


@pytest.mark.parametrize(
    "endpoint",
    [
        "/retention/churn-simulation/overview",
        "/retention/churn-simulation/customers",
        "/retention/churn-simulation/customers/synthetic-0001",
        "/retention/churn-simulation/rounds/day-000/customers",
        "/retention/round-cases",
        "/retention/round-email-jobs",
    ],
)
def test_authenticated_read_endpoints(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    endpoint: str,
) -> None:
    monkeypatch.setenv("RETENTION_API_KEY", "test-secret")

    response = client.get(
        endpoint,
        headers={"X-API-Key": "test-secret"},
    )

    assert response.status_code == 200


def test_authenticated_case_lookup(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RETENTION_API_KEY", "test-secret")

    headers = {"X-API-Key": "test-secret"}

    response = client.get(
        "/retention/churn-simulation/rounds/day-000/customers",
        headers=headers,
    )

    assert response.status_code == 200

    customer = response.json()["customers"][0]

    response = client.post(
        "/retention/round-cases",
        headers=headers,
        json={
            "round_id": customer["round_id"],
            "customer_id": customer["customer_id"],
            "action": customer["action"],
        },
    )

    assert response.status_code == 201

    case_id = response.json()["case_id"]

    response = client.get(
        f"/retention/round-cases/{case_id}",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["case_id"] == case_id


def prepare_pending_discount_case(client: TestClient) -> str:
    """Create a pending discount case with a registered approval link."""
    response = client.get("/retention/churn-simulation/rounds/day-000/customers")
    assert response.status_code == 200

    customer = next(
        item
        for item in response.json()["customers"]
        if item["action"] == "offer_discount"
    )

    response = client.post(
        "/retention/round-cases",
        json={
            "round_id": customer["round_id"],
            "customer_id": customer["customer_id"],
            "action": customer["action"],
        },
    )
    assert response.status_code == 201

    case_id = response.json()["case_id"]

    response = client.post(
        f"/retention/round-cases/{case_id}/approval-link",
        json={
            "approval_url": "http://localhost:5679/form/test",
            "approval_execution_id": "execution-123",
            "proposed_discount_percent": 10.0,
        },
    )
    assert response.status_code == 200

    return case_id


def prepare_approved_discount_case(client: TestClient) -> str:
    """Create and approve a discount case through the API."""
    case_id = prepare_pending_discount_case(client)

    response = client.post(
        f"/retention/round-cases/{case_id}/decision",
        json={
            "status": "approved",
            "approval_execution_id": "execution-123",
        },
    )
    assert response.status_code == 200

    return case_id


def test_email_job_creation_is_idempotent(
    client: TestClient,
) -> None:
    case_id = prepare_approved_discount_case(client)

    endpoint = f"/retention/round-cases/{case_id}/email-job"

    first = client.post(endpoint)
    second = client.post(endpoint)

    assert first.status_code == 201
    assert second.status_code == 200

    assert first.json()["created_now"] is True
    assert second.json()["created_now"] is False

    assert first.json()["case_id"] == second.json()["case_id"]
    assert first.json()["created_at"] == second.json()["created_at"]
    assert first.json()["body"] == second.json()["body"]

    outbox = client.get("/retention/round-email-jobs")

    assert outbox.status_code == 200
    assert outbox.json()["count"] == 1


def test_email_simulation_is_idempotent(
    client: TestClient,
) -> None:
    case_id = prepare_approved_discount_case(client)

    response = client.post(f"/retention/round-cases/{case_id}/email-job")
    assert response.status_code == 201

    endpoint = f"/retention/round-cases/{case_id}/simulate-email"

    first = client.post(endpoint)
    second = client.post(endpoint)

    assert first.status_code == 200
    assert second.status_code == 200

    assert first.json()["simulated_now"] is True
    assert second.json()["simulated_now"] is False

    assert first.json()["simulated_at"] is not None
    assert first.json()["simulated_at"] == second.json()["simulated_at"]

    case = client.get(f"/retention/round-cases/{case_id}")

    assert case.status_code == 200
    assert case.json()["status"] == "completed"

    outbox = client.get("/retention/round-email-jobs")

    assert outbox.json()["count"] == 1


def test_completed_case_returns_existing_email_job(
    client: TestClient,
) -> None:
    case_id = prepare_approved_discount_case(client)

    job_endpoint = f"/retention/round-cases/{case_id}/email-job"
    simulate_endpoint = f"/retention/round-cases/{case_id}/simulate-email"

    assert client.post(job_endpoint).status_code == 201
    assert client.post(simulate_endpoint).status_code == 200

    response = client.post(job_endpoint)

    assert response.status_code == 200
    assert response.json()["created_now"] is False
    assert response.json()["status"] == "simulated"

    case = client.get(f"/retention/round-cases/{case_id}")

    assert case.json()["status"] == "completed"

    outbox = client.get("/retention/round-email-jobs")

    assert outbox.json()["count"] == 1


def test_email_job_for_unknown_case_returns_404(
    client: TestClient,
) -> None:
    response = client.post("/retention/round-cases/missing/email-job")

    assert response.status_code == 404


def test_approval_request_is_idempotent(
    client: TestClient,
) -> None:
    case_id = prepare_approved_discount_case(client)

    before = client.get(f"/retention/round-cases/{case_id}")

    assert before.status_code == 200

    response = client.post(
        f"/retention/round-cases/{case_id}/decision",
        json={
            "status": "approved",
            "approval_execution_id": "execution-123",
        },
    )

    assert response.status_code == 200
    assert response.json() == before.json()


def test_conflicting_decision_returns_409(
    client: TestClient,
) -> None:
    case_id = prepare_approved_discount_case(client)

    response = client.post(
        f"/retention/round-cases/{case_id}/decision",
        json={
            "status": "rejected",
            "approval_execution_id": "execution-123",
        },
    )

    assert response.status_code == 409

    case = client.get(f"/retention/round-cases/{case_id}")

    assert case.status_code == 200
    assert case.json()["status"] == "approved"


def test_completed_case_accepts_repeated_approval(
    client: TestClient,
) -> None:
    case_id = prepare_approved_discount_case(client)

    assert client.post(f"/retention/round-cases/{case_id}/email-job").status_code == 201

    assert (
        client.post(f"/retention/round-cases/{case_id}/simulate-email").status_code
        == 200
    )

    response = client.post(
        f"/retention/round-cases/{case_id}/decision",
        json={
            "status": "approved",
            "approval_execution_id": "execution-123",
        },
    )

    assert response.status_code == 200
    assert response.json()["status"] == "completed"

    outbox = client.get("/retention/round-email-jobs")

    assert outbox.status_code == 200
    assert outbox.json()["count"] == 1


def test_repeated_case_creation_preserves_approval(
    client: TestClient,
) -> None:
    case_id = prepare_approved_discount_case(client)

    before = client.get(f"/retention/round-cases/{case_id}").json()

    response = client.post(
        "/retention/round-cases",
        json={
            "round_id": before["round_id"],
            "customer_id": before["customer_id"],
            "action": before["action"],
        },
    )

    assert response.status_code == 200

    case = response.json()

    assert case.pop("created_now") is False
    assert case == before
    assert case["status"] == "approved"
    assert case["approval_execution_id"] == "execution-123"


def test_repeated_case_creation_preserves_completion(
    client: TestClient,
) -> None:
    case_id = prepare_approved_discount_case(client)

    assert client.post(f"/retention/round-cases/{case_id}/email-job").status_code == 201

    assert (
        client.post(f"/retention/round-cases/{case_id}/simulate-email").status_code
        == 200
    )

    before = client.get(f"/retention/round-cases/{case_id}").json()

    response = client.post(
        "/retention/round-cases",
        json={
            "round_id": before["round_id"],
            "customer_id": before["customer_id"],
            "action": before["action"],
        },
    )

    assert response.status_code == 200

    case = response.json()

    assert case.pop("created_now") is False
    assert case == before
    assert case["status"] == "completed"

    outbox = client.get("/retention/round-email-jobs")

    assert outbox.status_code == 200
    assert outbox.json()["count"] == 1


def test_repeated_case_creation_rejects_different_action(
    client: TestClient,
) -> None:
    case_id = prepare_approved_discount_case(client)

    before = client.get(f"/retention/round-cases/{case_id}").json()

    response = client.post(
        "/retention/round-cases",
        json={
            "round_id": before["round_id"],
            "customer_id": before["customer_id"],
            "action": "send_email",
        },
    )

    assert response.status_code == 422

    after = client.get(f"/retention/round-cases/{case_id}").json()

    assert after == before


def test_repeated_case_creation_preserves_dispatch_failure(
    client: TestClient,
) -> None:
    customers = client.get(
        "/retention/churn-simulation/rounds/day-000/customers"
    ).json()["customers"]

    customer = next(item for item in customers if item["action"] == "offer_discount")

    payload = {
        "round_id": customer["round_id"],
        "customer_id": customer["customer_id"],
        "action": customer["action"],
    }

    created = client.post(
        "/retention/round-cases",
        json=payload,
    )

    assert created.status_code == 201

    case_id = created.json()["case_id"]

    failed = client.post(f"/retention/round-cases/{case_id}/dispatch-failed")

    assert failed.status_code == 200
    assert failed.json()["status"] == "dispatch_failed"

    repeated = client.post(
        "/retention/round-cases",
        json=payload,
    )

    assert repeated.status_code == 200
    assert repeated.json()["created_now"] is False
    assert repeated.json()["status"] == "dispatch_failed"


def test_failed_dispatch_can_be_recovered(
    client: TestClient,
) -> None:
    customers = client.get(
        "/retention/churn-simulation/rounds/day-000/customers"
    ).json()["customers"]

    customer = next(item for item in customers if item["action"] == "offer_discount")

    response = client.post(
        "/retention/round-cases",
        json={
            "round_id": customer["round_id"],
            "customer_id": customer["customer_id"],
            "action": customer["action"],
        },
    )

    assert response.status_code == 201

    case_id = response.json()["case_id"]

    failed = client.post(f"/retention/round-cases/{case_id}/dispatch-failed")

    assert failed.status_code == 200
    assert failed.json()["status"] == "dispatch_failed"

    endpoint = f"/retention/round-cases/{case_id}/recover-dispatch"

    first = client.post(endpoint)
    second = client.post(endpoint)

    assert first.status_code == 200
    assert first.json()["status"] == "pending"
    assert first.json()["recovered_now"] is True

    assert second.status_code == 200
    assert second.json()["status"] == "pending"
    assert second.json()["recovered_now"] is False

    cases = client.get("/retention/round-cases")

    assert cases.json()["count"] == 1


def test_approved_case_cannot_be_recovered(
    client: TestClient,
) -> None:
    case_id = prepare_approved_discount_case(client)

    before = client.get(f"/retention/round-cases/{case_id}").json()

    response = client.post(f"/retention/round-cases/{case_id}/recover-dispatch")

    assert response.status_code == 409

    after = client.get(f"/retention/round-cases/{case_id}").json()

    assert after == before


def test_unknown_dispatch_recovery_returns_404(
    client: TestClient,
) -> None:
    response = client.post("/retention/round-cases/missing/recover-dispatch")

    assert response.status_code == 404


def test_approval_registration_uses_configured_ttl(
    client,
    monkeypatch,
):
    monkeypatch.setenv(
        "RETENTION_APPROVAL_TTL_SECONDS",
        "3600",
    )

    before = datetime.now(UTC).replace(microsecond=0)

    case_id = prepare_pending_discount_case(client)

    after = datetime.now(UTC).replace(microsecond=0)

    response = client.get(f"/retention/round-cases/{case_id}")

    assert response.status_code == 200

    case = response.json()

    expires_at = datetime.strptime(
        case["approval_expires_at"],
        "%Y-%m-%d %H:%M:%S",
    ).replace(tzinfo=UTC)

    assert before + timedelta(hours=1) <= expires_at <= after + timedelta(hours=1)

    assert case["status"] == "pending"
    assert "approval_url" not in case


@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_expired_approval_returns_conflict(
    client,
    decision,
):
    case_id = prepare_pending_discount_case(client)

    with sqlite3.connect(churn_simulation_database()) as connection:
        connection.execute(
            """
            UPDATE retention_round_cases
            SET approval_expires_at = '2000-01-01 00:00:00'
            WHERE case_id = ?
            """,
            (case_id,),
        )

    before = client.get(f"/retention/round-cases/{case_id}").json()

    response = client.post(
        f"/retention/round-cases/{case_id}/decision",
        json={
            "status": decision,
            "approval_execution_id": "execution-123",
        },
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Approval has expired"

    after = client.get(f"/retention/round-cases/{case_id}").json()

    assert after == before
    assert after["status"] == "pending"

    response = client.post(f"/retention/round-cases/{case_id}/email-job")

    assert response.status_code == 409


def test_api_registration_retry_preserves_expiration(
    client,
    monkeypatch,
):
    monkeypatch.setenv(
        "RETENTION_APPROVAL_TTL_SECONDS",
        "3600",
    )

    case_id = prepare_pending_discount_case(client)

    before = client.get(f"/retention/round-cases/{case_id}").json()

    monkeypatch.setenv(
        "RETENTION_APPROVAL_TTL_SECONDS",
        "864000",
    )

    response = client.post(
        f"/retention/round-cases/{case_id}/approval-link",
        json={
            "approval_url": "http://localhost:5679/form/test",
            "approval_execution_id": "execution-123",
            "proposed_discount_percent": 10.0,
        },
    )

    assert response.status_code in {200, 201}
    assert response.json()["registered_now"] is False
    assert response.json()["approval_expires_at"] == before["approval_expires_at"]

    after = client.get(f"/retention/round-cases/{case_id}").json()

    assert after == before


def test_expired_approval_recovery_lifecycle(client):
    case_id = prepare_pending_discount_case(client)
    endpoint = f"/retention/round-cases/{case_id}"

    with sqlite3.connect(churn_simulation_database()) as connection:
        connection.execute(
            """
            UPDATE retention_round_cases
            SET approval_expires_at = '2000-01-01 00:00:00'
            WHERE case_id = ?
            """,
            (case_id,),
        )

    recovery_payload = {
        "expected_execution_id": "execution-123",
        "reason": "expired",
    }

    response = client.post(
        f"{endpoint}/recover-approval",
        json=recovery_payload,
    )

    assert response.status_code == 200

    recovered = response.json()

    assert recovered["recovered_now"] is True
    assert recovered["status"] == "pending"
    assert recovered["approval_execution_id"] is None
    assert recovered["approval_expires_at"] is None

    response = client.post(
        f"{endpoint}/recover-approval",
        json=recovery_payload,
    )

    assert response.status_code == 200
    assert response.json()["recovered_now"] is False

    response = client.post(
        f"{endpoint}/approval-link",
        json={
            "approval_url": "http://localhost:5679/form/test",
            "approval_execution_id": "execution-123",
            "proposed_discount_percent": 10.0,
        },
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Approval execution has been revoked"

    response = client.post(
        f"{endpoint}/approval-link",
        json={
            "approval_url": "http://localhost:5679/form/new",
            "approval_execution_id": "execution-new",
            "proposed_discount_percent": 10.0,
        },
    )

    assert response.status_code == 200
    assert response.json()["registered_now"] is True
    assert response.json()["approval_expires_at"]

    before = client.get(endpoint).json()

    response = client.post(
        f"{endpoint}/recover-approval",
        json=recovery_payload,
    )

    assert response.status_code == 409

    response = client.post(
        f"{endpoint}/decision",
        json={
            "status": "approved",
            "approval_execution_id": "execution-123",
        },
    )

    assert response.status_code == 409
    assert client.get(endpoint).json() == before

    response = client.post(
        f"{endpoint}/decision",
        json={
            "status": "approved",
            "approval_execution_id": "execution-new",
        },
    )

    assert response.status_code == 200
    assert response.json()["status"] == "approved"


def test_active_approval_recovery_returns_conflict(client):
    case_id = prepare_pending_discount_case(client)
    endpoint = f"/retention/round-cases/{case_id}"

    before = client.get(endpoint).json()

    response = client.post(
        f"{endpoint}/recover-approval",
        json={
            "expected_execution_id": "execution-123",
            "reason": "expired",
        },
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Approval has not expired"

    assert client.get(endpoint).json() == before


def test_completed_case_cannot_recover_approval(client):
    case_id = prepare_approved_discount_case(client)
    endpoint = f"/retention/round-cases/{case_id}"

    response = client.post(f"{endpoint}/email-job")
    assert response.status_code in {200, 201}

    response = client.post(f"{endpoint}/simulate-email")
    assert response.status_code == 200

    before = client.get(endpoint).json()

    assert before["status"] == "completed"

    response = client.post(
        f"{endpoint}/recover-approval",
        json={
            "expected_execution_id": (before["approval_execution_id"]),
            "reason": "execution_terminated",
        },
    )

    assert response.status_code == 409
    assert client.get(endpoint).json() == before


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {
            "expected_execution_id": "",
            "reason": "expired",
        },
        {
            "expected_execution_id": "execution-123",
            "reason": "invalid",
        },
    ],
)
def test_invalid_approval_recovery_request(client, payload):
    case_id = prepare_pending_discount_case(client)
    endpoint = f"/retention/round-cases/{case_id}"

    before = client.get(endpoint).json()

    response = client.post(
        f"{endpoint}/recover-approval",
        json=payload,
    )

    assert response.status_code == 422
    assert client.get(endpoint).json() == before


def test_get_active_approval_link(client: TestClient) -> None:
    case_id = prepare_pending_discount_case(client)

    response = client.get(f"/retention/round-cases/{case_id}/approval-link")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"

    payload = response.json()

    assert payload["available"] is True
    assert payload["case_id"] == case_id
    assert payload["approval_execution_id"] == "execution-123"
    assert payload["approval_url"] == "http://localhost:5679/form/test"
    assert payload["approval_expires_at"]


def test_unknown_case_has_unavailable_approval_link(
    client: TestClient,
) -> None:
    response = client.get("/retention/round-cases/day-000:synthetic-9999/approval-link")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"available": False}


@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_decided_case_has_unavailable_approval_link(
    client: TestClient,
    decision: str,
) -> None:
    case_id = prepare_pending_discount_case(client)

    decision_response = client.post(
        f"/retention/round-cases/{case_id}/decision",
        json={
            "status": decision,
            "approval_execution_id": "execution-123",
        },
    )

    assert decision_response.status_code == 200

    response = client.get(f"/retention/round-cases/{case_id}/approval-link")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"available": False}


def test_approval_link_requires_authenticated_read(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case_id = prepare_pending_discount_case(client)

    monkeypatch.setenv("RETENTION_API_KEY", "test-secret")

    response = client.get(
        f"/retention/round-cases/{case_id}/approval-link",
        headers={"X-API-Key": "test-secret"},
    )

    assert response.status_code == 200
    assert response.json()["available"] is True
    assert response.json()["case_id"] == case_id


def test_case_details_do_not_expose_approval_url(
    client: TestClient,
) -> None:
    case_id = prepare_pending_discount_case(client)

    response = client.get(f"/retention/round-cases/{case_id}")

    assert response.status_code == 200
    assert "approval_url" not in response.json()
    assert "http://localhost:5679/form/test" not in response.text


def test_case_list_does_not_expose_approval_urls(
    client: TestClient,
) -> None:
    case_id = prepare_pending_discount_case(client)

    response = client.get("/retention/round-cases")

    assert response.status_code == 200

    cases = response.json()["cases"]

    assert any(case["case_id"] == case_id for case in cases)
    assert all("approval_url" not in case for case in cases)
    assert "http://localhost:5679/form/test" not in response.text

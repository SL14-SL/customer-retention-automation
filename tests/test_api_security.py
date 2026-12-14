"""Tests for API-key authentication."""

import pytest
from fastapi.testclient import TestClient

from customer_retention_automation.api.app import app

client = TestClient(app)

WRITE_ENDPOINT = "/retention/round-cases"

READ_ENDPOINTS = (
    "/retention/churn-simulation/overview",
    "/retention/churn-simulation/customers",
    "/retention/churn-simulation/customers/synthetic-0001",
    "/retention/churn-simulation/rounds/day-000/customers",
    "/retention/round-cases",
    "/retention/round-cases/day-000:synthetic-0001",
    "/retention/round-cases/day-000:synthetic-0001/approval-link",
    "/retention/round-email-jobs",
)


def test_demo_mode_allows_requests_without_api_key(monkeypatch):
    monkeypatch.delenv("RETENTION_API_KEY", raising=False)

    response = client.post(
        WRITE_ENDPOINT,
        json={},
    )

    assert response.status_code == 422


def test_missing_api_key_is_rejected(monkeypatch):
    monkeypatch.setenv("RETENTION_API_KEY", "test-secret")

    response = client.post(
        WRITE_ENDPOINT,
        json={},
    )

    assert response.status_code == 401


def test_invalid_api_key_is_rejected(monkeypatch):
    monkeypatch.setenv("RETENTION_API_KEY", "test-secret")

    response = client.post(
        WRITE_ENDPOINT,
        headers={"X-API-Key": "wrong-secret"},
        json={},
    )

    assert response.status_code == 401


def test_valid_api_key_is_accepted(monkeypatch):
    monkeypatch.setenv("RETENTION_API_KEY", "test-secret")

    response = client.post(
        WRITE_ENDPOINT,
        headers={"X-API-Key": "test-secret"},
        json={},
    )

    assert response.status_code == 422


def test_healthcheck_does_not_require_api_key(monkeypatch):
    monkeypatch.setenv("RETENTION_API_KEY", "test-secret")

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("endpoint", READ_ENDPOINTS)
def test_read_endpoint_rejects_missing_api_key(
    monkeypatch,
    endpoint,
):
    monkeypatch.setenv("RETENTION_API_KEY", "test-secret")

    response = client.get(endpoint)

    assert response.status_code == 401


@pytest.mark.parametrize("endpoint", READ_ENDPOINTS)
def test_read_endpoint_rejects_invalid_api_key(
    monkeypatch,
    endpoint,
):
    monkeypatch.setenv("RETENTION_API_KEY", "test-secret")

    response = client.get(
        endpoint,
        headers={"X-API-Key": "wrong-secret"},
    )

    assert response.status_code == 401


WRITE_ENDPOINTS = (
    "/retention/round-cases",
    "/retention/round-cases/test-case/decision",
    "/retention/round-cases/test-case/approval-link",
    "/retention/round-cases/test-case/dispatch-failed",
    "/retention/round-cases/test-case/email-job",
    "/retention/round-cases/test-case/simulate-email",
    "/retention/round-cases/test-case/recover-dispatch",
    "/retention/round-cases/test-case/recover-approval",
)


@pytest.mark.parametrize("endpoint", WRITE_ENDPOINTS)
@pytest.mark.parametrize("api_key", [None, "wrong-secret"])
def test_write_endpoints_require_valid_api_key(
    monkeypatch: pytest.MonkeyPatch,
    endpoint: str,
    api_key: str | None,
) -> None:
    monkeypatch.setenv("RETENTION_API_KEY", "test-secret")

    headers = {"X-API-Key": api_key} if api_key else {}

    response = client.post(
        endpoint,
        headers=headers,
        json={},
    )

    assert response.status_code == 401

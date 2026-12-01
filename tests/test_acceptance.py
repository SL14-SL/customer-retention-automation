"""Tests for the read-only retention acceptance checks."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from scripts.check_acceptance import (
    API_CASES,
    API_EMAILS,
    API_SIMULATION,
    ENVIRONMENTS,
    build_snapshot,
    case_is_consistent,
    check_approvals,
    check_preflight,
    check_round,
    compare_snapshots,
    fingerprint,
    get_json,
    has_active_approval,
    has_valid_discount,
    index_records,
    report_checks,
)


def make_case(
    action="offer_discount",
    status="pending",
    **overrides,
):
    """Create a representative retention case."""
    case = {
        "case_id": "day-000:customer-001",
        "customer_id": "customer-001",
        "round_id": "day-000",
        "action": action,
        "status": status,
        "churn_probability": 0.9,
        "approval_execution_id": "123",
        "approval_expires_at": (datetime.now(UTC) + timedelta(hours=24)).isoformat(),
        "proposed_discount_percent": 10.0,
    }

    case.update(overrides)
    return case


def make_job(**overrides):
    """Create a representative simulated email job."""
    job = {
        "case_id": "day-000:customer-001",
        "customer_id": "customer-001",
        "status": "simulated",
        "subject": "Retention offer",
        "body": "We offer you a 10% discount.",
        "simulated_at": "2026-01-01 12:00:00",
    }

    job.update(overrides)
    return job


def make_state(cases=None, jobs=None):
    """Build the combined acceptance API state."""
    cases = [] if cases is None else cases
    jobs = [] if jobs is None else jobs

    return {
        "cases": {
            "count": len(cases),
            "cases": cases,
        },
        "email_jobs": {
            "count": len(jobs),
            "jobs": jobs,
        },
    }


def make_client(handler):
    """Create an isolated HTTP client without network access."""
    return httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="http://localhost:8002",
    )


def make_state_client(state):
    """Serve case and email responses from memory."""

    def handler(request):
        assert request.method == "GET"
        assert request.headers["X-API-Key"] == "test-key"

        if request.url.path == API_CASES:
            return httpx.Response(
                200,
                json=state["cases"],
            )

        if request.url.path == API_EMAILS:
            return httpx.Response(
                200,
                json=state["email_jobs"],
            )

        return httpx.Response(404)

    return make_client(handler)


@pytest.mark.parametrize(
    "discount",
    [0, -1, 101, None, "10", True, float("nan")],
)
def test_invalid_discounts(discount):
    case = make_case(
        proposed_discount_percent=discount,
    )

    assert not has_valid_discount(case)


@pytest.mark.parametrize("discount", [1, 10.0, 100])
def test_valid_discounts(discount):
    case = make_case(
        proposed_discount_percent=discount,
    )

    assert has_valid_discount(case)


def test_registered_approval_is_active():
    assert has_active_approval(make_case())


def test_approval_with_naive_utc_timestamp():
    deadline = datetime.now(UTC) + timedelta(hours=1)

    case = make_case(approval_expires_at=deadline.strftime("%Y-%m-%d %H:%M:%S"))

    assert has_active_approval(case)


@pytest.mark.parametrize(
    "overrides",
    [
        {"approval_execution_id": None},
        {"approval_expires_at": None},
        {"approval_expires_at": "invalid"},
        {"approval_expires_at": "2000-01-01 12:00:00"},
        {"proposed_discount_percent": 0},
    ],
)
def test_invalid_or_expired_approval(overrides):
    assert not has_active_approval(make_case(**overrides))


def test_completed_no_action_without_email():
    case = make_case(
        action="no_action",
        status="completed",
    )

    assert case_is_consistent(case, None)


def test_no_action_with_email_is_invalid():
    case = make_case(
        action="no_action",
        status="completed",
    )

    assert not case_is_consistent(case, make_job())


def test_completed_outreach_with_simulated_email():
    case = make_case(
        action="send_email",
        status="completed",
    )

    assert case_is_consistent(case, make_job())


def test_completed_outreach_without_email_is_invalid():
    case = make_case(
        action="send_email",
        status="completed",
    )

    assert not case_is_consistent(case, None)


@pytest.mark.parametrize(
    "overrides",
    [
        {"status": "pending"},
        {"customer_id": "different-customer"},
        {"case_id": "different-case"},
        {"simulated_at": None},
    ],
)
def test_invalid_outreach_email(overrides):
    case = make_case(
        action="send_email",
        status="completed",
    )

    assert not case_is_consistent(
        case,
        make_job(**overrides),
    )


def test_pending_discount_without_email():
    assert case_is_consistent(make_case(), None)


def test_pending_discount_with_email_is_invalid():
    assert not case_is_consistent(
        make_case(),
        make_job(),
    )


def test_rejected_discount_without_email():
    case = make_case(status="rejected")

    assert case_is_consistent(case, None)


def test_rejected_discount_with_email_is_invalid():
    case = make_case(status="rejected")

    assert not case_is_consistent(case, make_job())


def test_completed_discount_with_correct_email():
    case = make_case(status="completed")

    assert case_is_consistent(case, make_job())


def test_completed_discount_with_wrong_email():
    case = make_case(status="completed")

    job = make_job(body="We offer you a 20% discount.")

    assert not case_is_consistent(case, job)


@pytest.mark.parametrize(
    "status",
    ["approved", "dispatch_failed", "unknown"],
)
def test_incomplete_discount_processing(status):
    case = make_case(status=status)

    assert not case_is_consistent(case, None)


def test_duplicate_case_identifiers_rejected():
    with pytest.raises(
        ValueError,
        match="Duplicate case_id",
    ):
        index_records([make_case(), make_case()])


def test_fingerprint_independent_of_record_order():
    first = make_case()

    second = make_case(
        case_id="day-000:customer-002",
        customer_id="customer-002",
    )

    assert fingerprint([first, second]) == fingerprint([second, first])


def test_fingerprint_detects_record_changes():
    original = make_case()

    changed = {
        **original,
        "status": "rejected",
    }

    assert fingerprint([original]) != fingerprint([changed])


def test_snapshot_does_not_store_raw_data():
    case = make_case(approval_url="http://localhost/private-signature")

    snapshot = build_snapshot(
        make_state([case], [make_job()]),
        "e2e",
    )

    serialized = json.dumps(snapshot)

    assert snapshot["case_count"] == 1
    assert snapshot["email_job_count"] == 1

    assert "customer-001" not in serialized
    assert "private-signature" not in serialized
    assert "Retention offer" not in serialized
    assert "10% discount" not in serialized


@pytest.mark.parametrize("section", ["cases", "email_jobs"])
def test_snapshot_rejects_invalid_counts(section):
    state = make_state()

    state[section]["count"] = 1

    with pytest.raises(ValueError, match="Invalid"):
        build_snapshot(state, "e2e")


def test_identical_snapshots_pass():
    snapshot = build_snapshot(
        make_state([make_case()]),
        "e2e",
    )

    checks = compare_snapshots(
        snapshot,
        snapshot,
    )

    assert all(checks.values())


def test_snapshot_detects_changed_case():
    original = make_case()

    before = build_snapshot(
        make_state([original]),
        "e2e",
    )

    after = build_snapshot(
        make_state(
            [
                {
                    **original,
                    "status": "rejected",
                }
            ]
        ),
        "e2e",
    )

    checks = compare_snapshots(before, after)

    assert checks["Case count unchanged"]
    assert not checks["All case records unchanged"]


def test_snapshot_detects_changed_email():
    before = build_snapshot(
        make_state([], [make_job()]),
        "e2e",
    )

    after = build_snapshot(
        make_state(
            [],
            [make_job(body="Changed email content")],
        ),
        "e2e",
    )

    checks = compare_snapshots(before, after)

    assert checks["Email job count unchanged"]
    assert not checks["All email job records unchanged"]


def test_snapshot_detects_wrong_environment():
    state = make_state()

    before = build_snapshot(state, "demo")
    after = build_snapshot(state, "e2e")

    checks = compare_snapshots(before, after)

    assert not checks["Environment matches"]


def test_snapshot_detects_version_mismatch():
    before = build_snapshot(make_state(), "e2e")

    after = {
        **before,
        "version": 2,
    }

    checks = compare_snapshots(before, after)

    assert not checks["Snapshot version matches"]


def test_report_success_exit_code(capsys):
    assert report_checks({"Example": True}) == 0

    assert "PASS: Example" in capsys.readouterr().out


def test_report_failure_exit_code(capsys):
    assert report_checks({"Example": False}) == 1

    assert "FAIL: Example" in capsys.readouterr().out


def test_get_json_rejects_non_object_response():
    def handler(request):
        return httpx.Response(200, json=[])

    with (
        make_client(handler) as client,
        pytest.raises(TypeError),
    ):
        get_json(client, "/example")


def test_get_json_rejects_http_error():
    def handler(request):
        return httpx.Response(401)

    with (
        make_client(handler) as client,
        pytest.raises(httpx.HTTPStatusError),
    ):
        get_json(client, "/example")


def test_approval_checks_pass_for_consistent_state():
    state = make_state(
        [make_case(status="completed")],
        [make_job()],
    )

    with make_state_client(state) as client:
        checks = check_approvals(
            client,
            "test-key",
            require_approved=True,
        )

    assert all(checks.values())


def test_approval_checks_detect_orphan_email():
    state = make_state(
        [make_case()],
        [
            make_job(
                case_id="unknown-case",
            )
        ],
    )

    with make_state_client(state) as client:
        checks = check_approvals(
            client,
            "test-key",
        )

    assert not checks["No orphan email jobs"]


def test_required_approval_must_exist():
    state = make_state([make_case()])

    with make_state_client(state) as client:
        checks = check_approvals(
            client,
            "test-key",
            require_approved=True,
        )

    assert not checks["At least one approved offer processed"]


def test_required_rejection_must_exist():
    state = make_state([make_case()])

    with make_state_client(state) as client:
        checks = check_approvals(
            client,
            "test-key",
            require_rejected=True,
        )

    assert not checks["At least one rejected offer processed"]


def test_required_rejection_passes():
    state = make_state([make_case(status="rejected")])

    with make_state_client(state) as client:
        checks = check_approvals(
            client,
            "test-key",
            require_rejected=True,
        )

    assert all(checks.values())


def make_round_client(
    cases,
    jobs=None,
    evaluation_overrides=None,
):
    """Serve one evaluation round and its processing state."""
    evaluation = {
        "round_id": "day-000",
        "customer_id": "customer-001",
        "action": "offer_discount",
        "churn_probability": 0.9,
    }

    evaluation.update(evaluation_overrides or {})

    state = make_state(cases, jobs)

    def handler(request):
        assert request.method == "GET"
        assert request.headers["X-API-Key"] == "test-key"

        path = request.url.path

        if path == f"{API_SIMULATION}/rounds/day-000/customers":
            return httpx.Response(
                200,
                json={
                    "round_id": "day-000",
                    "count": 1,
                    "customers": [evaluation],
                },
            )

        if path == API_CASES:
            assert request.url.params["round_id"] == "day-000"

            return httpx.Response(
                200,
                json=state["cases"],
            )

        if path == API_EMAILS:
            return httpx.Response(
                200,
                json=state["email_jobs"],
            )

        return httpx.Response(404)

    return make_client(handler)


def test_round_checks_pass_for_consistent_case():
    with make_round_client([make_case()]) as client:
        checks = check_round(
            client,
            "test-key",
            "day-000",
        )

    assert all(checks.values())


def test_round_checks_detect_missing_case():
    with make_round_client([]) as client:
        checks = check_round(
            client,
            "test-key",
            "day-000",
        )

    assert not checks["Case count matches evaluations"]
    assert not checks["Case identifiers match evaluations"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"churn_probability": 0.8},
        {"action": "no_action"},
        {"round_id": "day-030"},
    ],
)
def test_round_checks_detect_evaluation_mismatch(overrides):
    case = make_case(**overrides)

    with make_round_client([case]) as client:
        checks = check_round(
            client,
            "test-key",
            "day-000",
        )

    assert not checks["Actions and risk scores match evaluations"]


def test_round_checks_detect_inconsistent_case():
    case = make_case(
        status="dispatch_failed",
    )

    with make_round_client([case]) as client:
        checks = check_round(
            client,
            "test-key",
            "day-000",
        )

    assert not checks["All cases in consistent lifecycle states"]


def make_preflight_client(
    *,
    dashboard_status=200,
    n8n_status=200,
    enforce_auth=True,
    existing_cases=None,
):
    """Mock all services required by the preflight checks."""
    state = make_state(existing_cases)

    def handler(request):
        assert request.method == "GET"

        path = request.url.path

        if path == "/health":
            return httpx.Response(
                200,
                json={"status": "ok"},
            )

        if path == "/_stcore/health":
            return httpx.Response(dashboard_status)

        if path == "/healthz":
            return httpx.Response(n8n_status)

        if enforce_auth and request.headers.get("X-API-Key") != "test-key":
            return httpx.Response(401)

        if path == f"{API_SIMULATION}/overview":
            return httpx.Response(
                200,
                json={
                    "population": 1,
                    "rounds": [
                        {
                            "round_id": "day-000",
                            "customer_count": 1,
                        }
                    ],
                },
            )

        if path == f"{API_SIMULATION}/rounds/day-000/customers":
            return httpx.Response(
                200,
                json={
                    "count": 1,
                    "customers": [
                        {
                            "round_id": "day-000",
                            "customer_id": "customer-001",
                            "action": "offer_discount",
                            "churn_probability": 0.9,
                        }
                    ],
                },
            )

        if path == API_CASES:
            return httpx.Response(
                200,
                json=state["cases"],
            )

        if path == API_EMAILS:
            return httpx.Response(
                200,
                json=state["email_jobs"],
            )

        return httpx.Response(404)

    return make_client(handler)


def test_preflight_passes_for_fresh_installation():
    with make_preflight_client() as client:
        checks = check_preflight(
            client,
            "test-key",
            ENVIRONMENTS["e2e"],
            fresh=True,
        )

    assert len(checks) == 13
    assert all(checks.values())


def test_preflight_detects_missing_authentication():
    with make_preflight_client(
        enforce_auth=False,
    ) as client:
        checks = check_preflight(
            client,
            "test-key",
            ENVIRONMENTS["e2e"],
        )

    assert not checks["Missing API key rejected"]
    assert not checks["Invalid API key rejected"]


def test_preflight_detects_unavailable_services():
    with make_preflight_client(
        dashboard_status=503,
        n8n_status=503,
    ) as client:
        checks = check_preflight(
            client,
            "test-key",
            ENVIRONMENTS["e2e"],
        )

    assert not checks["Dashboard health endpoint reachable"]
    assert not checks["n8n health endpoint reachable"]


def test_fresh_preflight_detects_existing_cases():
    with make_preflight_client(
        existing_cases=[make_case()],
    ) as client:
        checks = check_preflight(
            client,
            "test-key",
            ENVIRONMENTS["e2e"],
            fresh=True,
        )

    assert not checks["No retention cases created yet"]

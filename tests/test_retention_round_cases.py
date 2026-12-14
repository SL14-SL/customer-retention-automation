"""Tests for round-specific retention cases."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest

from customer_retention_automation.retention.round_cases import (
    RoundCaseConflictError,
    build_case_id,
    create_round_case,
    decide_round_case,
    get_round_approval_link,
    get_round_case,
    initialize_round_case_database,
    list_round_cases,
    mark_round_dispatch_failed,
    recover_round_approval,
    recover_round_dispatch,
    register_round_approval_link,
)
from customer_retention_automation.simulation.evaluations import (
    create_evaluation_round,
    record_evaluation,
)


@pytest.fixture
def database(tmp_path):
    database = tmp_path / "retention_rounds.sqlite"

    create_evaluation_round(database, "day-000", 0)
    create_evaluation_round(database, "day-030", 30)
    create_evaluation_round(database, "day-060", 60)

    record_evaluation(database, "day-000", "synthetic-0121", 0.92, "offer_discount")
    record_evaluation(database, "day-030", "synthetic-0121", 0.63, "send_email")
    record_evaluation(database, "day-060", "synthetic-0121", 0.22, "no_action")
    record_evaluation(database, "day-000", "synthetic-0139", 0.6, "send_email")

    return database


def create_discount_case(database):
    case_id = "day-000:synthetic-0121"

    create_round_case(database, "day-000", "synthetic-0121", "offer_discount")
    return case_id


def register_discount_approval(database, case_id):
    return register_round_approval_link(
        database,
        case_id,
        "http://localhost:5678/form/test",
        "execution-123",
        10.0,
    )


def test_build_case_id():
    assert build_case_id("day-030", "synthetic-0121") == "day-030:synthetic-0121"


def set_approval_expiration(database, case_id, expires_at):
    """Set a deterministic expiration timestamp for testing."""
    with sqlite3.connect(database) as connection:
        connection.execute(
            """
            UPDATE retention_round_cases
            SET approval_expires_at = ?
            WHERE case_id = ?
            """,
            (expires_at, case_id),
        )


@pytest.mark.parametrize(
    ("round_id", "customer_id"),
    [
        ("", "synthetic-0121"),
        ("day-000", ""),
        ("day:000", "synthetic-0121"),
        ("day-000", "synthetic:0121"),
    ],
)
def test_invalid_case_id(round_id, customer_id):
    with pytest.raises(ValueError):
        build_case_id(round_id, customer_id)


def test_create_discount_case(database):
    created = create_round_case(
        database,
        "day-000",
        "synthetic-0121",
        "offer_discount",
    )
    assert created

    case = get_round_case(database, "day-000:synthetic-0121")

    assert case is not None
    assert case["status"] == "pending"
    assert case["action"] == "offer_discount"
    assert case["simulation_day"] == 0
    assert case["churn_probability"] == pytest.approx(0.92)


def test_customer_can_have_cases_in_multiple_rounds(database):
    assert create_round_case(database, "day-000", "synthetic-0121", "offer_discount")
    assert create_round_case(database, "day-030", "synthetic-0121", "send_email")
    assert create_round_case(database, "day-060", "synthetic-0121", "no_action")

    cases = list_round_cases(database, customer_id="synthetic-0121")

    assert len(cases) == 3
    assert [case["simulation_day"] for case in cases] == [0, 30, 60]
    assert [case["status"] for case in cases] == [
        "pending",
        "pending",
        "completed",
    ]


def test_duplicate_case_is_ignored(database):
    assert create_round_case(database, "day-000", "synthetic-0121", "offer_discount")
    assert not create_round_case(
        database, "day-000", "synthetic-0121", "offer_discount"
    )
    assert len(list_round_cases(database)) == 1


def test_action_must_match_evaluation(database):
    with pytest.raises(ValueError, match="does not match"):
        create_round_case(database, "day-000", "synthetic-0121", "send_email")


def test_missing_evaluation_cannot_create_case(database):
    with pytest.raises(ValueError, match="No recorded evaluation"):
        create_round_case(database, "day-030", "synthetic-0139", "send_email")
    assert list_round_cases(database) == []


def test_no_action_is_completed_immediately(database):
    assert create_round_case(database, "day-060", "synthetic-0121", "no_action")

    case = get_round_case(database, "day-060:synthetic-0121")
    assert case is not None
    assert case["status"] == "completed"


def test_filter_cases_by_round(database):
    create_round_case(database, "day-000", "synthetic-0121", "offer_discount")
    create_round_case(database, "day-030", "synthetic-0121", "send_email")

    cases = list_round_cases(database, round_id="day-030")

    assert len(cases) == 1
    assert cases[0]["round_id"] == "day-030"


def test_unknown_case_returns_none(database):
    assert get_round_case(database, "missing") is None


def test_invalid_action_is_rejected(database):
    with pytest.raises(ValueError, match="Unsupported retention action"):
        create_round_case(
            database,
            "day-000",
            "synthetic-0121",
            "invalid_action",
        )


def test_approve_round_case(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    case = decide_round_case(database, case_id, "approved", "execution-123")

    assert case["status"] == "approved"


def test_reject_round_case(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    case = decide_round_case(database, case_id, "rejected", "execution-123")

    assert case["status"] == "rejected"


def test_decision_only_changes_target_case(database):
    case_id = create_discount_case(database)
    create_round_case(database, "day-030", "synthetic-0121", "send_email")
    register_discount_approval(database, case_id)

    decide_round_case(database, case_id, "approved", "execution-123")

    other = get_round_case(database, "day-030:synthetic-0121")

    assert other is not None
    assert other["status"] == "pending"


def test_decision_cannot_be_changed(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    decide_round_case(database, case_id, "approved", "execution-123")

    with pytest.raises(RoundCaseConflictError):
        decide_round_case(database, case_id, "rejected", "execution-123")


def test_outreach_does_not_support_approval(database):
    create_round_case(database, "day-030", "synthetic-0121", "send_email")

    with pytest.raises(RoundCaseConflictError):
        decide_round_case(
            database,
            "day-030:synthetic-0121",
            "approved",
            "execution-123",
        )


def test_missing_case_cannot_be_approved(database):
    with pytest.raises(LookupError):
        decide_round_case(
            database,
            "day-000:missing",
            "approved",
            "execution-123",
        )


def test_register_approval_link(database):
    case_id = create_discount_case(database)

    created = register_round_approval_link(
        database,
        case_id,
        "http://localhost:5678/form/test-approval",
        "execution-123",
        10.0,
    )

    assert created is True

    with sqlite3.connect(database) as connection:
        row = connection.execute(
            """
            SELECT
                approval_url,
                approval_execution_id,
                proposed_discount_percent
            FROM retention_round_cases
            WHERE case_id = ?
            """,
            (case_id,),
        ).fetchone()

    assert row == (
        "http://localhost:5678/form/test-approval",
        "execution-123",
        10.0,
    )


def test_register_approval_link_is_idempotent(database):
    case_id = create_discount_case(database)

    arguments = (
        database,
        case_id,
        "http://localhost:5678/form/test",
        "execution-123",
        10.0,
    )

    assert register_round_approval_link(*arguments)
    assert not register_round_approval_link(*arguments)


def test_cannot_replace_existing_approval_execution(database):
    case_id = create_discount_case(database)

    register_round_approval_link(
        database,
        case_id,
        "http://localhost/form/1",
        "execution-1",
        10.0,
    )

    with pytest.raises(RoundCaseConflictError):
        register_round_approval_link(
            database,
            case_id,
            "http://localhost/form/2",
            "execution-2",
            20.0,
        )


def test_mark_dispatch_failed(database):
    case_id = create_discount_case(database)

    failed = mark_round_dispatch_failed(database, case_id)

    assert failed["status"] == "dispatch_failed"

    stored = get_round_case(database, case_id)
    assert stored is not None
    assert stored["status"] == "dispatch_failed"


def test_cannot_mark_registered_approval_as_failed(database):
    case_id = create_discount_case(database)

    register_round_approval_link(
        database,
        case_id,
        "http://localhost/form/1",
        "execution-1",
        10.0,
    )

    with pytest.raises(RoundCaseConflictError):
        mark_round_dispatch_failed(database, case_id)

    case = get_round_case(database, case_id)
    assert case is not None
    assert case["status"] == "pending"


def test_outreach_cannot_mark_dispatch_failed(database):
    create_round_case(database, "day-030", "synthetic-0121", "send_email")

    with pytest.raises(RoundCaseConflictError):
        mark_round_dispatch_failed(database, "day-030:synthetic-0121")


def test_dispatch_failure_only_affects_target_case(database):
    discount_id = create_discount_case(database)
    outreach_id = "day-030:synthetic-0121"

    create_round_case(database, "day-030", "synthetic-0121", "send_email")

    mark_round_dispatch_failed(database, discount_id)

    discount = get_round_case(database, discount_id)
    outreach = get_round_case(database, outreach_id)

    assert discount is not None
    assert outreach is not None
    assert discount["status"] == "dispatch_failed"
    assert outreach["status"] == "pending"


def test_invalid_approval_url_is_rejected(database):
    case_id = create_discount_case(database)

    with pytest.raises(ValueError):
        register_round_approval_link(
            database,
            case_id,
            "not-a-url",
            "execution-123",
            10.0,
        )


def test_wrong_execution_cannot_approve(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    with pytest.raises(RoundCaseConflictError):
        decide_round_case(
            database,
            case_id,
            "approved",
            "execution-wrong",
        )

    case = get_round_case(database, case_id)
    assert case is not None
    assert case["status"] == "pending"


@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_identical_decision_is_idempotent(database, decision):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    first = decide_round_case(
        database,
        case_id,
        decision,
        "execution-123",
    )
    second = decide_round_case(
        database,
        case_id,
        decision,
        "execution-123",
    )

    assert first["status"] == decision
    assert second == first


@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_repeated_decision_requires_matching_execution(
    database,
    decision,
):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    decide_round_case(
        database,
        case_id,
        decision,
        "execution-123",
    )

    with pytest.raises(
        RoundCaseConflictError,
        match="Approval execution does not match",
    ):
        decide_round_case(
            database,
            case_id,
            decision,
            "execution-wrong",
        )


def test_rejected_decision_cannot_be_changed(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    decide_round_case(
        database,
        case_id,
        "rejected",
        "execution-123",
    )

    with pytest.raises(RoundCaseConflictError):
        decide_round_case(
            database,
            case_id,
            "approved",
            "execution-123",
        )

    case = get_round_case(database, case_id)

    assert case is not None
    assert case["status"] == "rejected"


def test_recover_failed_dispatch(database):
    case_id = create_discount_case(database)

    mark_round_dispatch_failed(database, case_id)

    case, recovered = recover_round_dispatch(database, case_id)

    assert recovered is True
    assert case["status"] == "pending"
    assert case["approval_execution_id"] is None
    assert case["proposed_discount_percent"] is None

    assert len(list_round_cases(database)) == 1


def test_dispatch_recovery_is_idempotent(database):
    case_id = create_discount_case(database)

    mark_round_dispatch_failed(database, case_id)

    first, first_recovered = recover_round_dispatch(
        database,
        case_id,
    )
    second, second_recovered = recover_round_dispatch(
        database,
        case_id,
    )

    assert first_recovered is True
    assert second_recovered is False
    assert first == second


def test_pending_case_does_not_require_recovery(database):
    case_id = create_discount_case(database)

    before = get_round_case(database, case_id)

    case, recovered = recover_round_dispatch(database, case_id)

    assert recovered is False
    assert case == before


def test_recovered_case_can_register_new_approval(database):
    case_id = create_discount_case(database)

    mark_round_dispatch_failed(database, case_id)
    recover_round_dispatch(database, case_id)

    registered = register_round_approval_link(
        database,
        case_id,
        "http://localhost:5678/form/recovered",
        "execution-recovered",
        10.0,
    )

    assert registered is True

    case = get_round_case(database, case_id)

    assert case is not None
    assert case["status"] == "pending"
    assert case["approval_execution_id"] == "execution-recovered"

    decided = decide_round_case(
        database,
        case_id,
        "approved",
        "execution-recovered",
    )

    assert decided["status"] == "approved"


def test_registered_approval_cannot_be_recovered(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    before = get_round_case(database, case_id)

    with pytest.raises(
        RoundCaseConflictError,
        match="already registered",
    ):
        recover_round_dispatch(database, case_id)

    assert get_round_case(database, case_id) == before


@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_decided_case_cannot_be_recovered(database, decision):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    decide_round_case(
        database,
        case_id,
        decision,
        "execution-123",
    )

    before = get_round_case(database, case_id)

    with pytest.raises(RoundCaseConflictError):
        recover_round_dispatch(database, case_id)

    assert get_round_case(database, case_id) == before


@pytest.mark.parametrize(
    ("round_id", "action"),
    [
        ("day-030", "send_email"),
        ("day-060", "no_action"),
    ],
)
def test_non_discount_case_cannot_be_recovered(
    database,
    round_id,
    action,
):
    create_round_case(
        database,
        round_id,
        "synthetic-0121",
        action,
    )

    case_id = f"{round_id}:synthetic-0121"

    before = get_round_case(database, case_id)

    with pytest.raises(RoundCaseConflictError):
        recover_round_dispatch(database, case_id)

    assert get_round_case(database, case_id) == before


def test_missing_case_cannot_be_recovered(database):
    with pytest.raises(LookupError):
        recover_round_dispatch(database, "missing")


def test_concurrent_case_creation_creates_only_one_case(database):
    workers = 4
    barrier = Barrier(workers)

    def create_case():
        barrier.wait(timeout=10)

        return create_round_case(
            database,
            "day-000",
            "synthetic-0121",
            "offer_discount",
        )

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(create_case) for _ in range(workers)]

        results = [future.result(timeout=30) for future in futures]

    assert results.count(True) == 1
    assert results.count(False) == workers - 1
    assert len(list_round_cases(database)) == 1


def test_concurrent_approval_registration_has_one_winner(database):
    case_id = create_discount_case(database)

    workers = 4
    barrier = Barrier(workers)

    def register_approval(index):
        execution_id = f"execution-{index}"

        barrier.wait(timeout=10)

        try:
            created = register_round_approval_link(
                database,
                case_id,
                f"http://localhost:5678/form/{index}",
                execution_id,
                10.0,
            )
        except RoundCaseConflictError:
            return None

        assert created is True

        return execution_id

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [
            executor.submit(register_approval, index) for index in range(workers)
        ]

        results = [future.result(timeout=30) for future in futures]

    winners = [result for result in results if result is not None]

    assert len(winners) == 1

    case = get_round_case(database, case_id)

    assert case is not None
    assert case["status"] == "pending"
    assert case["approval_execution_id"] == winners[0]


def test_concurrent_conflicting_decisions_have_one_winner(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    barrier = Barrier(2)

    def apply_decision(decision):
        barrier.wait(timeout=10)

        try:
            result = decide_round_case(
                database,
                case_id,
                decision,
                "execution-123",
            )
        except RoundCaseConflictError:
            return None

        return result["status"]

    with ThreadPoolExecutor(max_workers=2) as executor:
        approved = executor.submit(apply_decision, "approved")
        rejected = executor.submit(apply_decision, "rejected")

        results = [
            approved.result(timeout=30),
            rejected.result(timeout=30),
        ]

    winners = [result for result in results if result is not None]

    assert len(winners) == 1
    assert winners[0] in {"approved", "rejected"}

    case = get_round_case(database, case_id)

    assert case is not None
    assert case["status"] == winners[0]


def test_concurrent_database_initialization(database):
    workers = 8
    barrier = Barrier(workers)

    def initialize():
        barrier.wait(timeout=10)
        initialize_round_case_database(database)

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(initialize) for _ in range(workers)]

        for future in futures:
            future.result(timeout=30)

    with sqlite3.connect(database) as connection:
        columns = [
            row[1]
            for row in connection.execute("PRAGMA table_info(retention_round_cases)")
        ]

    assert columns.count("approval_url") == 1
    assert columns.count("approval_execution_id") == 1
    assert columns.count("proposed_discount_percent") == 1

    assert list_round_cases(database) == []


def test_approval_registration_stores_expiration(database):
    case_id = create_discount_case(database)

    before = datetime.now(UTC).replace(microsecond=0)

    register_round_approval_link(
        database,
        case_id,
        "http://localhost:5678/form/test",
        "execution-123",
        10.0,
        ttl_seconds=3600,
    )

    after = datetime.now(UTC).replace(microsecond=0)

    case = get_round_case(database, case_id)

    expires_at = datetime.strptime(
        case["approval_expires_at"],
        "%Y-%m-%d %H:%M:%S",
    ).replace(tzinfo=UTC)

    assert before + timedelta(hours=1) <= expires_at <= after + timedelta(hours=1)


def test_repeated_registration_preserves_expiration(database):
    case_id = create_discount_case(database)

    register_discount_approval(database, case_id)

    before = get_round_case(database, case_id)

    registered = register_round_approval_link(
        database,
        case_id,
        "http://localhost:5678/form/test",
        "execution-123",
        10.0,
        ttl_seconds=864_000,
    )

    after = get_round_case(database, case_id)

    assert registered is False
    assert before == after
    assert after["approval_expires_at"] is not None


@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_expired_approval_cannot_receive_decision(
    database,
    decision,
):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    set_approval_expiration(
        database,
        case_id,
        "2000-01-01 00:00:00",
    )

    before = get_round_case(database, case_id)

    with pytest.raises(
        RoundCaseConflictError,
        match="Approval has expired",
    ):
        decide_round_case(
            database,
            case_id,
            decision,
            "execution-123",
        )

    assert get_round_case(database, case_id) == before


def test_missing_expiration_prevents_decision(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    set_approval_expiration(
        database,
        case_id,
        None,
    )

    before = get_round_case(database, case_id)

    with pytest.raises(
        RoundCaseConflictError,
        match="no registered expiration",
    ):
        decide_round_case(
            database,
            case_id,
            "approved",
            "execution-123",
        )

    assert get_round_case(database, case_id) == before


@pytest.mark.parametrize("decision", ["approved", "rejected"])
def test_existing_decision_can_be_repeated_after_expiration(
    database,
    decision,
):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    decide_round_case(
        database,
        case_id,
        decision,
        "execution-123",
    )

    set_approval_expiration(
        database,
        case_id,
        "2000-01-01 00:00:00",
    )

    before = get_round_case(database, case_id)

    repeated = decide_round_case(
        database,
        case_id,
        decision,
        "execution-123",
    )

    assert repeated == before
    assert repeated["status"] == decision


@pytest.mark.parametrize("ttl_seconds", [0, -1])
def test_registration_rejects_invalid_ttl(
    database,
    ttl_seconds,
):
    case_id = create_discount_case(database)

    before = get_round_case(database, case_id)

    with pytest.raises(
        ValueError,
        match="validity period must be positive",
    ):
        register_round_approval_link(
            database,
            case_id,
            "http://localhost:5678/form/test",
            "execution-123",
            10.0,
            ttl_seconds=ttl_seconds,
        )

    assert get_round_case(database, case_id) == before


def test_existing_approval_expiration_migration(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    with sqlite3.connect(database) as connection:
        connection.execute(
            """
            UPDATE retention_round_cases
            SET updated_at = '2026-01-01 12:00:00'
            WHERE case_id = ?
            """,
            (case_id,),
        )

        connection.execute(
            """
            ALTER TABLE retention_round_cases
            DROP COLUMN approval_expires_at
            """
        )

    initialize_round_case_database(database)

    case = get_round_case(database, case_id)

    assert case["status"] == "pending"
    assert case["approval_execution_id"] == "execution-123"
    assert case["proposed_discount_percent"] == 10.0

    assert case["approval_expires_at"] == "2026-01-04 12:00:00"

    assert case["updated_at"] == "2026-01-01 12:00:00"

    initialize_round_case_database(database)

    assert get_round_case(database, case_id) == case


def test_recover_expired_approval(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    set_approval_expiration(
        database,
        case_id,
        "2000-01-01 00:00:00",
    )

    case, recovered = recover_round_approval(
        database,
        case_id,
        "execution-123",
        "expired",
    )

    assert recovered is True
    assert case["status"] == "pending"
    assert case["approval_execution_id"] is None
    assert case["proposed_discount_percent"] is None
    assert case["approval_expires_at"] is None

    with sqlite3.connect(database) as connection:
        row = connection.execute(
            """
            SELECT approval_url
            FROM retention_round_cases
            WHERE case_id = ?
            """,
            (case_id,),
        ).fetchone()

        revoked = connection.execute(
            """
            SELECT approval_execution_id, reason
            FROM retention_revoked_approvals
            WHERE case_id = ?
            """,
            (case_id,),
        ).fetchone()

    assert row == (None,)
    assert revoked == ("execution-123", "expired")


def test_active_approval_cannot_be_recovered_as_expired(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    before = get_round_case(database, case_id)

    with pytest.raises(
        RoundCaseConflictError,
        match="Approval has not expired",
    ):
        recover_round_approval(
            database,
            case_id,
            "execution-123",
            "expired",
        )

    assert get_round_case(database, case_id) == before


def test_manually_terminated_approval_can_be_recovered(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    case, recovered = recover_round_approval(
        database,
        case_id,
        "execution-123",
        "execution_terminated",
    )

    assert recovered is True
    assert case["status"] == "pending"
    assert case["approval_execution_id"] is None


def test_approval_recovery_requires_matching_execution(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    before = get_round_case(database, case_id)

    with pytest.raises(
        RoundCaseConflictError,
        match="Approval execution does not match",
    ):
        recover_round_approval(
            database,
            case_id,
            "execution-wrong",
            "execution_terminated",
        )

    assert get_round_case(database, case_id) == before


@pytest.mark.parametrize(
    "decision",
    ["approved", "rejected"],
)
def test_decided_approval_cannot_be_recovered(database, decision):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    decide_round_case(
        database,
        case_id,
        decision,
        "execution-123",
    )

    before = get_round_case(database, case_id)

    with pytest.raises(RoundCaseConflictError):
        recover_round_approval(
            database,
            case_id,
            "execution-123",
            "execution_terminated",
        )

    assert get_round_case(database, case_id) == before


def test_approval_recovery_is_idempotent(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    first, first_recovered = recover_round_approval(
        database,
        case_id,
        "execution-123",
        "execution_terminated",
    )

    second, second_recovered = recover_round_approval(
        database,
        case_id,
        "execution-123",
        "execution_terminated",
    )

    assert first_recovered is True
    assert second_recovered is False
    assert first == second


def test_revoked_execution_cannot_register_again(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    recover_round_approval(
        database,
        case_id,
        "execution-123",
        "execution_terminated",
    )

    before = get_round_case(database, case_id)

    with pytest.raises(
        RoundCaseConflictError,
        match="Approval execution has been revoked",
    ):
        register_discount_approval(database, case_id)

    assert get_round_case(database, case_id) == before


def test_recovered_approval_accepts_only_new_execution(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    recover_round_approval(
        database,
        case_id,
        "execution-123",
        "execution_terminated",
    )

    assert register_round_approval_link(
        database,
        case_id,
        "http://localhost:5678/form/new",
        "execution-new",
        10.0,
    )

    before = get_round_case(database, case_id)

    with pytest.raises(RoundCaseConflictError):
        decide_round_case(
            database,
            case_id,
            "approved",
            "execution-123",
        )

    with pytest.raises(RoundCaseConflictError):
        recover_round_approval(
            database,
            case_id,
            "execution-123",
            "execution_terminated",
        )

    assert get_round_case(database, case_id) == before

    decided = decide_round_case(
        database,
        case_id,
        "approved",
        "execution-new",
    )

    assert decided["status"] == "approved"


def test_multiple_recoveries_preserve_revoked_executions(database):
    case_id = create_discount_case(database)

    for index in range(3):
        execution_id = f"execution-{index}"

        assert register_round_approval_link(
            database,
            case_id,
            f"http://localhost:5678/form/{index}",
            execution_id,
            10.0,
        )

        _, recovered = recover_round_approval(
            database,
            case_id,
            execution_id,
            "execution_terminated",
        )

        assert recovered is True

    for index in range(3):
        with pytest.raises(
            RoundCaseConflictError,
            match="Approval execution has been revoked",
        ):
            register_round_approval_link(
                database,
                case_id,
                f"http://localhost:5678/form/{index}",
                f"execution-{index}",
                10.0,
            )


def test_concurrent_approval_recovery_has_one_winner(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    workers = 4
    barrier = Barrier(workers)

    def recover():
        barrier.wait(timeout=10)

        _, recovered = recover_round_approval(
            database,
            case_id,
            "execution-123",
            "execution_terminated",
        )

        return recovered

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(recover) for _ in range(workers)]

        results = [future.result(timeout=30) for future in futures]

    assert results.count(True) == 1
    assert results.count(False) == workers - 1

    case = get_round_case(database, case_id)

    assert case["status"] == "pending"
    assert case["approval_execution_id"] is None

    with sqlite3.connect(database) as connection:
        count = connection.execute(
            """
            SELECT COUNT(*)
            FROM retention_revoked_approvals
            WHERE case_id = ?
            """,
            (case_id,),
        ).fetchone()[0]

    assert count == 1


def test_unregistered_approval_cannot_be_recovered(database):
    case_id = create_discount_case(database)

    before = get_round_case(database, case_id)

    with pytest.raises(RoundCaseConflictError):
        recover_round_approval(
            database,
            case_id,
            "execution-123",
            "execution_terminated",
        )

    assert get_round_case(database, case_id) == before


def test_missing_case_cannot_recover_approval(database):
    with pytest.raises(LookupError):
        recover_round_approval(
            database,
            "missing",
            "execution-123",
            "expired",
        )


def test_concurrent_recovery_and_approval_have_one_winner(
    database,
):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    barrier = Barrier(2)

    def recover():
        barrier.wait(timeout=10)

        try:
            _, recovered = recover_round_approval(
                database,
                case_id,
                "execution-123",
                "execution_terminated",
            )
        except RoundCaseConflictError:
            return False

        return recovered

    def approve():
        barrier.wait(timeout=10)

        try:
            case = decide_round_case(
                database,
                case_id,
                "approved",
                "execution-123",
            )
        except RoundCaseConflictError:
            return False

        return case["status"] == "approved"

    with ThreadPoolExecutor(max_workers=2) as executor:
        recovery_future = executor.submit(recover)
        approval_future = executor.submit(approve)

        recovered = recovery_future.result(timeout=30)
        approved = approval_future.result(timeout=30)

    assert recovered != approved

    case = get_round_case(database, case_id)

    if recovered:
        assert case["status"] == "pending"
        assert case["approval_execution_id"] is None
    else:
        assert case["status"] == "approved"
        assert case["approval_execution_id"] == "execution-123"


def test_get_active_round_approval_link(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    approval = get_round_approval_link(database, case_id)

    assert approval is not None
    assert approval["case_id"] == case_id
    assert approval["approval_url"] == "http://localhost:5678/form/test"
    assert approval["approval_execution_id"] == "execution-123"
    assert approval["approval_expires_at"] is not None


def test_unknown_case_has_no_approval_link(database):
    approval = get_round_approval_link(
        database,
        "day-000:synthetic-9999",
    )

    assert approval is None


def test_unregistered_case_has_no_approval_link(database):
    case_id = create_discount_case(database)

    assert get_round_approval_link(database, case_id) is None


def test_expired_approval_link_is_not_returned(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    set_approval_expiration(
        database,
        case_id,
        "2000-01-01 00:00:00",
    )

    assert get_round_approval_link(database, case_id) is None


@pytest.mark.parametrize(
    "decision",
    ["approved", "rejected"],
)
def test_decided_case_has_no_approval_link(database, decision):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    decide_round_case(
        database,
        case_id,
        decision,
        "execution-123",
    )

    assert get_round_approval_link(database, case_id) is None


@pytest.mark.parametrize(
    ("round_id", "customer_id", "action"),
    [
        ("day-030", "synthetic-0121", "send_email"),
        ("day-060", "synthetic-0121", "no_action"),
    ],
)
def test_non_discount_case_has_no_approval_link(
    database,
    round_id,
    customer_id,
    action,
):
    create_round_case(
        database,
        round_id,
        customer_id,
        action,
    )

    case_id = build_case_id(round_id, customer_id)

    assert get_round_approval_link(database, case_id) is None


def test_approval_url_is_excluded_from_case_details(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    case = get_round_case(database, case_id)

    assert case is not None
    assert "approval_url" not in case
    assert case["approval_execution_id"] == "execution-123"


def test_approval_url_is_excluded_from_case_list(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    cases = list_round_cases(database)

    assert len(cases) == 1
    assert "approval_url" not in cases[0]
    assert cases[0]["approval_execution_id"] == "execution-123"


def test_recovered_approval_link_is_no_longer_available(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    assert get_round_approval_link(database, case_id) is not None

    _, recovered = recover_round_approval(
        database,
        case_id,
        "execution-123",
        "execution_terminated",
    )

    assert recovered is True
    assert get_round_approval_link(database, case_id) is None


def test_recovered_case_returns_only_replacement_approval_link(database):
    case_id = create_discount_case(database)
    register_discount_approval(database, case_id)

    original = get_round_approval_link(database, case_id)

    assert original is not None

    recover_round_approval(
        database,
        case_id,
        "execution-123",
        "execution_terminated",
    )

    assert register_round_approval_link(
        database,
        case_id,
        "http://localhost:5679/form-waiting/456?signature=new",
        "execution-new",
        10.0,
    )

    replacement = get_round_approval_link(database, case_id)

    assert replacement is not None
    assert replacement["case_id"] == case_id
    assert replacement["approval_execution_id"] == "execution-new"
    assert replacement["approval_url"] == (
        "http://localhost:5679/form-waiting/456?signature=new"
    )
    assert replacement["approval_url"] != original["approval_url"]

"""Tests for round-specific simulated email delivery."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from customer_retention_automation.retention.round_cases import (
    RoundCaseConflictError,
    create_round_case,
    decide_round_case,
    get_round_case,
    register_round_approval_link,
)
from customer_retention_automation.retention.round_email import (
    create_round_email_job,
    list_round_email_jobs,
    simulate_round_email,
)
from customer_retention_automation.simulation.evaluations import (
    create_evaluation_round,
    record_evaluation,
)


@pytest.fixture
def database(tmp_path):
    database = tmp_path / "simulation.sqlite"

    for round_id, day, probability, action in [
        ("day-000", 0, 0.9, "offer_discount"),
        ("day-030", 30, 0.65, "send_email"),
        ("day-060", 60, 0.2, "no_action"),
    ]:
        create_evaluation_round(database, round_id, day)
        record_evaluation(
            database,
            round_id,
            "synthetic-0121",
            probability,
            action,
        )
        create_round_case(
            database,
            round_id,
            "synthetic-0121",
            action,
        )

    return database


def register_discount(database):
    case_id = "day-000:synthetic-0121"

    register_round_approval_link(
        database,
        case_id,
        "http://localhost:5678/form/test",
        "execution-123",
        10.0,
    )


def test_approved_discount_creates_email(database):
    case_id = "day-000:synthetic-0121"

    register_discount(database)
    decide_round_case(database, case_id, "approved", "execution-123")

    job, created = create_round_email_job(database, case_id)

    assert created
    assert job["case_id"] == case_id
    assert job["status"] == "pending"
    assert "retention offer" in job["subject"]
    assert "10%" in job["body"]


def test_discount_requires_approval(database):
    with pytest.raises(RoundCaseConflictError):
        create_round_email_job(
            database,
            "day-000:synthetic-0121",
        )


def test_outreach_creates_email_without_approval(database):
    job, created = create_round_email_job(
        database,
        "day-030:synthetic-0121",
    )

    assert created
    assert job["status"] == "pending"


def test_no_action_cannot_create_email(database):
    with pytest.raises(RoundCaseConflictError):
        create_round_email_job(
            database,
            "day-060:synthetic-0121",
        )


def test_email_job_is_idempotent(database):
    case_id = "day-030:synthetic-0121"

    first, first_created = create_round_email_job(database, case_id)
    second, second_created = create_round_email_job(database, case_id)

    assert first_created
    assert not second_created
    assert first == second
    assert len(list_round_email_jobs(database)) == 1


def test_simulated_delivery_completes_target_case(database):
    case_id = "day-030:synthetic-0121"

    create_round_email_job(database, case_id)

    job, simulated = simulate_round_email(database, case_id)

    assert simulated
    assert job["status"] == "simulated"
    assert job["simulated_at"] is not None

    case = get_round_case(database, case_id)

    assert case is not None
    assert case["status"] == "completed"

    discount = get_round_case(
        database,
        "day-000:synthetic-0121",
    )

    assert discount is not None
    assert discount["status"] == "pending"


def test_simulated_delivery_is_idempotent(database):
    case_id = "day-030:synthetic-0121"

    create_round_email_job(database, case_id)

    first, first_simulated = simulate_round_email(database, case_id)
    second, second_simulated = simulate_round_email(database, case_id)

    assert first_simulated
    assert not second_simulated
    assert first == second


def test_two_rounds_can_have_separate_emails(database):
    discount_id = "day-000:synthetic-0121"
    outreach_id = "day-030:synthetic-0121"

    register_discount(database)
    decide_round_case(database, discount_id, "approved", "execution-123")

    create_round_email_job(database, discount_id)
    create_round_email_job(database, outreach_id)

    simulate_round_email(database, discount_id)
    simulate_round_email(database, outreach_id)

    jobs = list_round_email_jobs(
        database,
        customer_id="synthetic-0121",
    )

    assert len(jobs) == 2
    assert [job["case_id"] for job in jobs] == [
        discount_id,
        outreach_id,
    ]
    assert all(job["status"] == "simulated" for job in jobs)


def test_missing_case_is_rejected(database):
    with pytest.raises(LookupError):
        create_round_email_job(database, "day-000:missing")


def test_missing_email_job_is_rejected(database):
    with pytest.raises(LookupError):
        simulate_round_email(
            database,
            "day-030:synthetic-0121",
        )


def test_rejected_discount_cannot_create_email(database):
    case_id = "day-000:synthetic-0121"

    register_discount(database)
    decide_round_case(database, case_id, "rejected", "execution-123")

    with pytest.raises(RoundCaseConflictError):
        create_round_email_job(database, case_id)


def test_completed_discount_accepts_repeated_approval(database):
    case_id = "day-000:synthetic-0121"

    register_discount(database)
    decide_round_case(
        database,
        case_id,
        "approved",
        "execution-123",
    )

    create_round_email_job(database, case_id)
    simulate_round_email(database, case_id)

    completed = get_round_case(database, case_id)

    repeated = decide_round_case(
        database,
        case_id,
        "approved",
        "execution-123",
    )

    assert completed is not None
    assert repeated["status"] == "completed"
    assert repeated == completed
    assert len(list_round_email_jobs(database)) == 1


def test_completed_discount_cannot_be_rejected(database):
    case_id = "day-000:synthetic-0121"

    register_discount(database)
    decide_round_case(
        database,
        case_id,
        "approved",
        "execution-123",
    )

    create_round_email_job(database, case_id)
    simulate_round_email(database, case_id)

    with pytest.raises(RoundCaseConflictError):
        decide_round_case(
            database,
            case_id,
            "rejected",
            "execution-123",
        )

    case = get_round_case(database, case_id)

    assert case is not None
    assert case["status"] == "completed"


def test_completed_discount_rejects_wrong_execution(database):
    case_id = "day-000:synthetic-0121"

    register_discount(database)
    decide_round_case(
        database,
        case_id,
        "approved",
        "execution-123",
    )

    create_round_email_job(database, case_id)
    simulate_round_email(database, case_id)

    with pytest.raises(
        RoundCaseConflictError,
        match="Approval execution does not match",
    ):
        decide_round_case(
            database,
            case_id,
            "approved",
            "execution-wrong",
        )


def test_concurrent_email_job_creation_creates_one_job(database):
    case_id = "day-030:synthetic-0121"

    workers = 4
    barrier = Barrier(workers)

    def create_job():
        barrier.wait(timeout=10)

        return create_round_email_job(database, case_id)

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(create_job) for _ in range(workers)]

        results = [future.result(timeout=30) for future in futures]

    created_flags = [created for _, created in results]

    assert created_flags.count(True) == 1
    assert created_flags.count(False) == workers - 1

    jobs = [job for job, _ in results]

    assert all(job == jobs[0] for job in jobs)
    assert len(list_round_email_jobs(database)) == 1


def test_concurrent_email_simulation_completes_only_once(database):
    case_id = "day-030:synthetic-0121"

    create_round_email_job(database, case_id)

    workers = 4
    barrier = Barrier(workers)

    def simulate():
        barrier.wait(timeout=10)

        return simulate_round_email(database, case_id)

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(simulate) for _ in range(workers)]

        results = [future.result(timeout=30) for future in futures]

    simulated_flags = [simulated for _, simulated in results]

    assert simulated_flags.count(True) == 1
    assert simulated_flags.count(False) == workers - 1

    jobs = [job for job, _ in results]

    assert all(job == jobs[0] for job in jobs)
    assert jobs[0]["status"] == "simulated"

    case = get_round_case(database, case_id)

    assert case is not None
    assert case["status"] == "completed"

    assert len(list_round_email_jobs(database)) == 1


def test_expired_discount_approval_cannot_create_email_job(
    database,
):
    case_id = "day-000:synthetic-0121"

    create_round_case(
        database,
        "day-000",
        "synthetic-0121",
        "offer_discount",
    )

    register_round_approval_link(
        database,
        case_id,
        "http://localhost:5678/form/test",
        "execution-123",
        10.0,
    )

    with sqlite3.connect(database) as connection:
        connection.execute(
            """
            UPDATE retention_round_cases
            SET approval_expires_at = '2000-01-01 00:00:00'
            WHERE case_id = ?
            """,
            (case_id,),
        )

    with pytest.raises(
        RoundCaseConflictError,
        match="Approval has expired",
    ):
        decide_round_case(
            database,
            case_id,
            "approved",
            "execution-123",
        )

    with pytest.raises(RoundCaseConflictError):
        create_round_email_job(database, case_id)

    assert list_round_email_jobs(database) == []

    case = get_round_case(database, case_id)

    assert case["status"] == "pending"

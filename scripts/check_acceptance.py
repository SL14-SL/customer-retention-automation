"""Read-only acceptance checks for the retention automation demo."""

import argparse
import hashlib
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

import httpx

API_CASES = "/retention/round-cases"
API_EMAILS = "/retention/round-email-jobs"
API_SIMULATION = "/retention/churn-simulation"

ENVIRONMENTS = {
    "demo": {
        "api": "http://localhost:8001",
        "dashboard": "http://localhost:8504",
        "n8n": "http://localhost:5679",
    },
    "e2e": {
        "api": "http://localhost:8002",
        "dashboard": "http://localhost:8505",
        "n8n": "http://localhost:5680",
    },
}

ACTIONS = {
    "no_action",
    "send_email",
    "offer_discount",
}


def get_json(client, path, api_key=None):
    """Retrieve JSON without exposing credentials."""
    headers = {}

    if api_key is not None:
        headers["X-API-Key"] = api_key

    response = client.get(path, headers=headers)
    response.raise_for_status()

    payload = response.json()

    if not isinstance(payload, dict):
        raise TypeError("Expected a JSON object")

    return payload


def load_state(client, api_key):
    """Read the current case and email state."""
    return {
        "cases": get_json(client, API_CASES, api_key),
        "email_jobs": get_json(client, API_EMAILS, api_key),
    }


def index_records(records, key="case_id"):
    """Index records and reject duplicate identifiers."""
    result = {record[key]: record for record in records}

    if len(result) != len(records):
        raise ValueError(f"Duplicate {key} detected")

    return result


def report_checks(checks):
    """Print a concise acceptance report."""
    for name, passed in checks.items():
        print(f"{'PASS' if passed else 'FAIL'}: {name}")

    passed = sum(bool(value) for value in checks.values())

    print(f"\nAcceptance checks: {passed}/{len(checks)} passed")

    return 0 if all(checks.values()) else 1


def check_preflight(client, api_key, environment, fresh=False):
    """Check service availability, authentication and evaluations."""
    health = get_json(client, "/health")

    overview = get_json(
        client,
        f"{API_SIMULATION}/overview",
        api_key,
    )

    unauthorized = client.get(
        f"{API_SIMULATION}/overview",
    )

    invalid_key = client.get(
        f"{API_SIMULATION}/overview",
        headers={
            "X-API-Key": f"{api_key}-invalid",
        },
    )

    rounds = overview["rounds"]
    round_ids = [item["round_id"] for item in rounds]

    customer_ids = set()
    counts_match = True
    evaluations_valid = True

    for round_data in rounds:
        round_id = round_data["round_id"]

        payload = get_json(
            client,
            f"{API_SIMULATION}/rounds/{quote(round_id, safe='')}/customers",
            api_key,
        )

        customers = payload["customers"]

        counts_match &= (
            payload["count"] == len(customers) == round_data["customer_count"]
        )

        ids = {customer["customer_id"] for customer in customers}

        evaluations_valid &= len(ids) == len(customers) and all(
            customer["action"] in ACTIONS
            and customer["round_id"] == round_id
            and 0 <= customer["churn_probability"] <= 1
            for customer in customers
        )

        customer_ids.update(ids)

    dashboard = client.get(f"{environment['dashboard']}/_stcore/health")

    n8n = client.get(f"{environment['n8n']}/healthz")

    checks = {
        "API health endpoint reachable": bool(health),
        "Dashboard health endpoint reachable": (dashboard.status_code == 200),
        "n8n health endpoint reachable": (n8n.status_code == 200),
        "Valid API key accepted": True,
        "Missing API key rejected": (unauthorized.status_code == 401),
        "Invalid API key rejected": (invalid_key.status_code == 401),
        "Evaluation rounds available": bool(rounds),
        "Evaluation round IDs unique": (len(round_ids) == len(set(round_ids))),
        "Evaluation counts match overview": counts_match,
        "Customer evaluations valid": evaluations_valid,
        "Population matches evaluated customers": (
            overview["population"] == len(customer_ids) and bool(customer_ids)
        ),
    }

    if fresh:
        state = load_state(client, api_key)

        checks["No retention cases created yet"] = (
            state["cases"]["count"] == 0 and not state["cases"]["cases"]
        )

        checks["No email jobs created yet"] = (
            state["email_jobs"]["count"] == 0 and not state["email_jobs"]["jobs"]
        )

    print(f"Population: {overview['population']}")
    print(f"Evaluation rounds: {len(rounds)}")

    return checks


def has_valid_discount(case):
    """Check that the case contains a valid discount proposal."""
    discount = case.get("proposed_discount_percent")

    return (
        isinstance(discount, (int, float))
        and not isinstance(discount, bool)
        and 0 < discount <= 100
    )


def has_active_approval(case):
    """Check whether an approval is registered and unexpired."""
    if not case.get("approval_execution_id"):
        return False

    expires_at = case.get("approval_expires_at")

    if not expires_at or not has_valid_discount(case):
        return False

    try:
        deadline = datetime.fromisoformat(expires_at)
    except ValueError:
        return False

    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=UTC)

    return deadline > datetime.now(UTC)


def has_simulated_email(case, job):
    """Check that an email belongs to the case and was simulated."""
    return (
        job is not None
        and job["case_id"] == case["case_id"]
        and job["customer_id"] == case["customer_id"]
        and job["status"] == "simulated"
        and bool(job.get("simulated_at"))
    )


def case_is_consistent(case, job):
    """Check the expected stable lifecycle state of one case."""
    action = case["action"]
    status = case["status"]

    if action == "no_action":
        return status == "completed" and job is None

    if action == "send_email":
        return status == "completed" and has_simulated_email(case, job)

    if action != "offer_discount":
        return False

    if status == "pending":
        return has_active_approval(case) and job is None

    if not case.get("approval_execution_id"):
        return False

    if not has_valid_discount(case):
        return False

    if status == "rejected":
        return job is None

    if status == "completed":
        discount = case["proposed_discount_percent"]

        return has_simulated_email(case, job) and f"{discount:g}%" in job["body"]

    return False


def check_round(client, api_key, round_id):
    """Compare one evaluation round against processed cases."""
    evaluations = get_json(
        client,
        f"{API_SIMULATION}/rounds/{quote(round_id, safe='')}/customers",
        api_key,
    )

    response = client.get(
        API_CASES,
        params={"round_id": round_id},
        headers={"X-API-Key": api_key},
    )
    response.raise_for_status()

    cases = response.json()
    jobs = get_json(client, API_EMAILS, api_key)

    expected = {
        f"{round_id}:{customer['customer_id']}": customer
        for customer in evaluations["customers"]
    }

    actual = index_records(cases["cases"])
    email_jobs = index_records(jobs["jobs"])

    matching_cases = expected.keys() == actual.keys()

    correct_evaluations = matching_cases and all(
        actual[case_id]["customer_id"] == customer["customer_id"]
        and actual[case_id]["round_id"] == round_id
        and actual[case_id]["action"] == customer["action"]
        and actual[case_id]["churn_probability"] == customer["churn_probability"]
        for case_id, customer in expected.items()
    )

    inconsistent_cases = [
        case_id
        for case_id, case in actual.items()
        if not case_is_consistent(
            case,
            email_jobs.get(case_id),
        )
    ]

    print(f"Round: {round_id}")
    print(f"Expected customers: {evaluations['count']}")
    print(f"Processed cases: {cases['count']}")

    if inconsistent_cases:
        print("Inconsistent cases: " + ", ".join(inconsistent_cases[:10]))

    return {
        "Evaluation count valid": (
            evaluations["count"] == len(evaluations["customers"]) == len(expected)
            and bool(expected)
        ),
        "Case count matches evaluations": (
            cases["count"] == len(actual) == evaluations["count"]
        ),
        "Case identifiers match evaluations": matching_cases,
        "Actions and risk scores match evaluations": (correct_evaluations),
        "All cases in consistent lifecycle states": (not inconsistent_cases),
        "Email job count valid": (jobs["count"] == len(email_jobs)),
    }


def check_approvals(
    client,
    api_key,
    require_approved=False,
    require_rejected=False,
):
    """Check approval outcomes and email consistency."""
    state = load_state(client, api_key)

    cases = index_records(state["cases"]["cases"])
    jobs = index_records(state["email_jobs"]["jobs"])

    discounts = [case for case in cases.values() if case["action"] == "offer_discount"]

    approved = [case for case in discounts if case["status"] == "completed"]

    rejected = [case for case in discounts if case["status"] == "rejected"]

    pending = [case for case in discounts if case["status"] == "pending"]

    inconsistent = [
        case_id
        for case_id, case in cases.items()
        if not case_is_consistent(
            case,
            jobs.get(case_id),
        )
    ]

    print(f"Discount cases: {len(discounts)}")
    print(f"Completed approvals: {len(approved)}")
    print(f"Rejected approvals: {len(rejected)}")
    print(f"Pending approvals: {len(pending)}")

    if inconsistent:
        print("Inconsistent cases: " + ", ".join(inconsistent[:10]))

    checks = {
        "Discount cases available": bool(discounts),
        "Case count valid": (state["cases"]["count"] == len(cases)),
        "Email job count valid": (state["email_jobs"]["count"] == len(jobs)),
        "No orphan email jobs": (jobs.keys() <= cases.keys()),
        "All pending approvals registered and unexpired": (
            all(has_active_approval(case) for case in pending)
        ),
        "Rejected offers have no email jobs": (
            all(case["case_id"] not in jobs for case in rejected)
        ),
        "All cases and email jobs consistent": (not inconsistent),
    }

    if require_approved:
        checks["At least one approved offer processed"] = bool(approved)

    if require_rejected:
        checks["At least one rejected offer processed"] = bool(rejected)

    return checks


def fingerprint(records):
    """Create an order-independent fingerprint of API records."""
    indexed = index_records(records)

    serialized = json.dumps(
        indexed,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )

    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def build_snapshot(state, environment_name):
    """Build a snapshot without storing raw customer or email data."""
    cases = state["cases"]["cases"]
    jobs = state["email_jobs"]["jobs"]

    if state["cases"]["count"] != len(cases):
        raise ValueError("Invalid case count")

    if state["email_jobs"]["count"] != len(jobs):
        raise ValueError("Invalid email job count")

    return {
        "version": 1,
        "environment": environment_name,
        "case_count": len(cases),
        "email_job_count": len(jobs),
        "cases_sha256": fingerprint(cases),
        "email_jobs_sha256": fingerprint(jobs),
    }


def compare_snapshots(before, after):
    """Check that reprocessing did not change persisted records."""
    return {
        "Snapshot version matches": (before["version"] == after["version"]),
        "Environment matches": (before["environment"] == after["environment"]),
        "Case count unchanged": (before["case_count"] == after["case_count"]),
        "All case records unchanged": (before["cases_sha256"] == after["cases_sha256"]),
        "Email job count unchanged": (
            before["email_job_count"] == after["email_job_count"]
        ),
        "All email job records unchanged": (
            before["email_jobs_sha256"] == after["email_jobs_sha256"]
        ),
    }


def parse_arguments():
    """Configure acceptance check commands."""
    parser = argparse.ArgumentParser(
        description="Read-only retention automation acceptance checks."
    )

    parser.add_argument(
        "--e2e",
        action="store_true",
        help="Use the isolated E2E environment",
    )

    commands = parser.add_subparsers(
        dest="command",
        required=True,
    )

    preflight = commands.add_parser("preflight")

    preflight.add_argument(
        "--fresh",
        action="store_true",
        help="Require an unprocessed fresh installation",
    )

    round_parser = commands.add_parser("round")

    round_parser.add_argument(
        "--round",
        default="day-000",
    )

    approval = commands.add_parser("approval")

    approval.add_argument(
        "--require-approved",
        action="store_true",
    )

    approval.add_argument(
        "--require-rejected",
        action="store_true",
    )

    for command in ("snapshot", "compare"):
        subparser = commands.add_parser(command)

        subparser.add_argument(
            "--file",
            type=Path,
            default=None,
        )

    return parser.parse_args()


def main():
    """Run the selected read-only acceptance check."""
    args = parse_arguments()

    api_key = os.getenv("RETENTION_API_KEY")

    if not api_key or not api_key.strip():
        print("FAIL: RETENTION_API_KEY is not configured")
        return 1

    environment_name = "e2e" if args.e2e else "demo"
    environment = ENVIRONMENTS[environment_name]

    print(f"Environment: {environment_name}")
    print(f"Command: {args.command}\n")

    try:
        with httpx.Client(
            base_url=environment["api"],
            timeout=15,
            trust_env=False,
        ) as client:
            if args.command == "preflight":
                checks = check_preflight(
                    client,
                    api_key,
                    environment,
                    fresh=args.fresh,
                )

            elif args.command == "round":
                checks = check_round(
                    client,
                    api_key,
                    args.round,
                )

            elif args.command == "approval":
                checks = check_approvals(
                    client,
                    api_key,
                    require_approved=args.require_approved,
                    require_rejected=args.require_rejected,
                )

            else:
                path = args.file or (
                    Path(tempfile.gettempdir())
                    / f"retention-acceptance-{environment_name}.json"
                )

                snapshot = build_snapshot(
                    load_state(client, api_key),
                    environment_name,
                )

                if args.command == "snapshot":
                    path.write_text(
                        json.dumps(snapshot, indent=2) + "\n",
                        encoding="utf-8",
                    )

                    print(f"Snapshot saved: {path}")
                    print(f"Cases: {snapshot['case_count']}")
                    print(f"Email jobs: {snapshot['email_job_count']}")

                    return 0

                before = json.loads(path.read_text(encoding="utf-8"))

                checks = compare_snapshots(before, snapshot)

        return report_checks(checks)

    except httpx.HTTPStatusError as exc:
        print(f"FAIL: HTTP {exc.response.status_code}")
        return 1

    except httpx.RequestError:
        print("FAIL: Service request failed")
        return 1

    except (OSError, ValueError, KeyError, TypeError):
        print("FAIL: Invalid API response or snapshot")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

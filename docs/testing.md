# Testing and Acceptance

The project includes automated tests, an isolated Docker Compose
environment, and a reusable read-only acceptance CLI.

For local development and automated quality checks, see
[Local Development](development.md).

## Isolated End-to-End Testing

A separate Docker Compose configuration allows testing a fresh
installation without affecting the main demo.

Complete the environment configuration described in
[Installation and Configuration](setup.md) before starting
the isolated environment.

### Start the Environment

```bash
docker compose -p retention-e2e-check \
  -f compose.yaml \
  -f compose.e2e.yaml \
  up -d --build
```

The isolated environment uses separate Docker volumes and ports:

| Service | URL |
|---|---|
| FastAPI | http://localhost:8002/docs |
| Streamlit | http://localhost:8505 |
| n8n | http://localhost:5680 |

### Import Credentials and Workflows

Open http://localhost:5680 and create the initial n8n owner
account.

Provision the API credential and import both workflows:

```bash
bash scripts/setup_n8n.sh \
  --e2e \
  --provision-credential \
  --overwrite
```

Open the imported workflows in n8n and execute the `day-000`
simulation round.

Verify that:

- The main workflow completes successfully.
- Retention cases appear in the dashboard.
- Discount proposals initiate approval executions.
- Approved offers generate simulated email jobs.
- Repeated workflow execution does not create duplicate cases
  or email jobs.

The approval simulation helper currently targets the main demo
environment only. Use manual approval forms in the isolated
environment.

### Reimport Workflows

To reimport workflow definitions without replacing the existing
credential:

```bash
bash scripts/setup_n8n.sh --e2e --overwrite
```

Existing workflows with matching IDs may be overwritten.

See [Import Safety](setup.md#import-safety).

### Stop the Environment

To remove the isolated containers while preserving their
persistent data:

```bash
docker compose -p retention-e2e-check \
  -f compose.yaml \
  -f compose.e2e.yaml \
  down
```

### Reset the Environment

To completely remove the isolated test environment, including
its persistent data:

```bash
docker compose -p retention-e2e-check \
  -f compose.yaml \
  -f compose.e2e.yaml \
  down -v
```

**Warning:** The `-v` option permanently removes the isolated
environment's volumes and data. It does not remove the main
demo's volumes.

## Acceptance CLI

The project includes a reusable, read-only acceptance CLI for
verifying installation readiness, workflow processing, approval
consistency, and idempotency.

The CLI does not trigger workflows, submit approval forms,
or modify retention records.

### Prerequisites

Install the development dependencies and load the API
configuration:

```bash
uv sync --locked --dev

set -a
source .env
set +a
```

The following commands target the isolated E2E environment.

Omit `--e2e` to verify the main demo.

### Available Commands

| Command | Purpose |
|---|---|
| `preflight` | Verify service availability, authentication, and evaluation data |
| `round` | Verify processed cases against customer evaluations |
| `approval` | Verify approval states and simulated email consistency |
| `snapshot` | Capture record counts and SHA-256 fingerprints |
| `compare` | Detect changes against a previously captured state |

### Installation Verification

```bash
uv run python scripts/check_acceptance.py --e2e preflight
```

To additionally require an unprocessed fresh installation:

```bash
uv run python scripts/check_acceptance.py --e2e preflight --fresh
```

The `--fresh` option requires that no retention cases or email
jobs have been created.

### Evaluation Round Verification

```bash
uv run python scripts/check_acceptance.py \
  --e2e round --round day-000
```

The expected customer count, case identifiers, retention
actions, and risk scores are derived from the stored
evaluation data.

### Approval Verification

```bash
uv run python scripts/check_acceptance.py --e2e approval
```

To require at least one processed approval and one rejection:

```bash
uv run python scripts/check_acceptance.py --e2e approval \
  --require-approved \
  --require-rejected
```

Pending approvals are permitted when they are registered,
unexpired, and do not have associated email jobs.

### Idempotency Verification

Capture the current state:

```bash
uv run python scripts/check_acceptance.py --e2e snapshot
```

Execute the same workflow again using the same round and
configuration.

Compare the resulting state:

```bash
uv run python scripts/check_acceptance.py --e2e compare
```

The comparison detects changes to individual case and email
job records, even when their total counts remain unchanged.

### Snapshot Storage

Snapshots are stored in the system's temporary directory by
default:

- Main demo: `retention-acceptance-demo.json`
- Isolated environment: `retention-acceptance-e2e.json`

A custom snapshot path can be specified using `--file`.

Snapshots contain only record counts, environment information,
format metadata, and SHA-256 fingerprints.

They do not contain raw customer records, email content,
API keys, or signed approval URLs.

Creating a new snapshot at the same path replaces the
previous baseline.

### Interpreting Results

The CLI reports individual PASS/FAIL results.

| Exit code | Meaning |
|---|---|
| `0` | All selected checks passed |
| `1` | Verification or service request failed |
| `2` | Invalid command-line arguments |

Run checks after workflow execution and downstream processing
have completed.

Case and email records are retrieved through separate API
requests rather than a single database transaction.

Avoid concurrent workflow processing or approval decisions
during snapshot comparisons.

The CLI verifies observable application state. It does not
independently verify n8n execution history or the delivery
of real emails.

## Approval and Dashboard Tests

The automated test suite covers the approval lifecycle across
the database, API, dashboard client, and Streamlit rendering logic.

Test coverage includes:

- Active, expired, and revoked approval links.
- Replacement approval executions after recovery.
- API authentication and response caching directives.
- Validation of local n8n approval form URLs.
- Missing or inconsistent approval response fields.
- Pending discount selection and dashboard filtering.
- Approval button visibility and error handling.
- Exclusion of signed approval URLs from case listings,
  dashboard tables, and CSV exports.

Run the relevant test modules:

```bash
uv run pytest \
  tests/test_approval_links.py \
  tests/test_retention_round_cases.py \
  tests/test_api.py \
  tests/test_api_security.py \
  tests/test_retention_dashboard.py \
  -q
```

Dashboard rendering tests use mocked Streamlit components
and API responses. They can run without a live n8n instance
or running Docker containers.

The isolated end-to-end environment supports verification
of the complete workflow integration.

## Automated Acceptance Tests

The acceptance CLI is covered by 64 automated tests using
mocked HTTP responses.

No running Docker services are required.

```bash
uv run pytest tests/test_acceptance.py -q
```

The tests cover successful and unsuccessful verification
scenarios, lifecycle consistency, approval expiration,
duplicate identifiers, and snapshot comparisons.

## Further Information

- [Installation and Configuration](setup.md)
- [Reliability and Recovery](reliability.md)
- [Local Development](development.md)
# Local Development

This guide describes the local Python development environment
and automated quality checks.

For the containerized application, see
[Installation and Configuration](setup.md).

## Requirements

- Python 3.12 or newer
- uv
- Git

Docker and Docker Compose are additionally required for
containerized integration testing.

## Install Dependencies

Run the following command from the repository root:

```bash
uv sync --locked --dev
```

## Code Formatting

Check formatting:

```bash
uv run ruff format --check src tests scripts retention_dashboard.py
```

Apply formatting:

```bash
uv run ruff format src tests scripts retention_dashboard.py
```

## Linting

Run the static code checks:

```bash
uv run ruff check src tests scripts retention_dashboard.py
```

Apply supported automatic fixes:

```bash
uv run ruff check src tests scripts retention_dashboard.py --fix
```

The local formatting and linting commands use the same scope
as GitHub Actions.

## Automated Tests

Run the complete test suite:

```bash
uv run pytest -q
```

The current implementation includes 383 automated tests.

The tests cover application behavior, including:

- Customer simulation and evaluation data.
- Retention case processing and persistence.
- Approval registration, decisions, expiration, and recovery.
- API authentication and configuration.
- Email job creation and simulated delivery.
- Dashboard data processing.
- Workflow export consistency.
- Credential provisioning and installation helpers.
- Acceptance verification and snapshot comparison.

Tests use isolated temporary SQLite databases, mocked HTTP
responses, and controlled test environments.

They do not modify the running Docker demo.

## Installation Helper Checks

Validate the Bash script syntax:

```bash
bash -n scripts/setup_n8n.sh
```

The installation helper and credential generator are also
covered by automated tests.

## Docker Compose Validation

Configure the API key as described in the
[installation guide](setup.md) before validating the
Docker Compose configuration.

```bash
docker compose config --quiet
```

Build the application image:

```bash
docker compose build api
```

## Continuous Integration

GitHub Actions runs quality checks for pushes and pull
requests.

The CI workflow includes:

1. Locked dependency installation.
2. Ruff formatting checks.
3. Ruff linting.
4. Automated tests.
5. Docker Compose configuration validation.
6. Application image build.

The CI workflow is defined in
[`.github/workflows/ci.yml`](../.github/workflows/ci.yml).

## Integration Testing

Use the isolated E2E environment for practical installation,
workflow, approval, persistence, and idempotency verification.

See [Testing and Acceptance](testing.md).

## Documentation

- [Project Overview](../README.md)
- [Installation and Configuration](setup.md)
- [Running the Demo](usage.md)
- [Security](security.md)
- [Reliability and Recovery](reliability.md)
- [Testing and Acceptance](testing.md)
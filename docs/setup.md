# Installation and Configuration

This guide describes the local Docker Compose deployment of the
Customer Retention Automation demo.

For a project overview, see the [README](../README.md).

## Prerequisites

- Docker and Docker Compose
- Git
- Bash
- Python 3
- A web browser

Python 3 and Bash are required for the installation helper.

uv is required for local development, automated tests, the approval
simulation helper, and the acceptance CLI.

On Windows, running the installation commands through WSL is
recommended.

## 1. Clone the Repository

```bash
git clone https://github.com/SL14-SL/customer-retention-automation.git
cd customer-retention-automation
```

Run the following commands from the repository root.

## 2. Configure the Environment

The Docker Compose deployment uses API-key authentication to protect
all retention and simulation data endpoints.

The health endpoint does not require authentication.

Create a local configuration file:

```bash
cp -n .env.example .env
chmod 600 .env
```

Generate a strong random API key:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Open `.env` and set `RETENTION_API_KEY` to the generated value.

### Environment Variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `RETENTION_API_KEY` | Yes | None | Shared API authentication key |
| `RETENTION_APPROVAL_TTL_SECONDS` | No | `259200` | Approval validity period in seconds (72 hours) |

The installation helper validates that the API key is not empty
and does not use a known placeholder value.

The approval validity period must be a positive integer.

The `.env` file is excluded from version control and Docker build
contexts. Keep the generated API key private.

Use the same configuration when starting the application and
provisioning the n8n credential.

The `.env` file must use shell-compatible syntax because local
installation and verification commands source it directly.

Avoid conflicting environment variables when starting Docker
Compose or running the installation helper.

For additional security information, see [Security](security.md).

## 3. Start the Application

```bash
docker compose up --build -d
```

Docker Compose starts the following services:

| Service | URL |
|---|---|
| FastAPI documentation | http://localhost:8001/docs |
| Streamlit dashboard | http://localhost:8504 |
| n8n | http://localhost:5679 |

An initialization service automatically creates 300 synthetic
customers and generates three simulation rounds.

Inspect the service status:

```bash
docker compose ps -a
```

The expected state is:

| Service | Expected status |
|---|---|
| `init-demo` | Exited (0) |
| `api` | Running and healthy |
| `retention-dashboard` | Running |
| `n8n` | Running |

## 4. Set Up n8n

Open http://localhost:5679 and complete the initial n8n
owner-account setup.

Once the account has been created, initialize the API credential
and import both workflows:

```bash
bash scripts/setup_n8n.sh --provision-credential --overwrite
```

### Installation Helper

The setup script:

1. Validates the Docker installation and local configuration.
2. Checks the API key and approval validity period.
3. Verifies that the API and n8n services are running.
4. Verifies connectivity and authentication against the running API.
5. Temporarily stops n8n.
6. Imports the Retention API Header Auth credential.
7. Imports both workflow definitions.
8. Restarts n8n.

Invalid configuration or failed API authentication prevents the
import from starting.

If an import fails after n8n has been stopped, the script attempts
to restart n8n before exiting.

Open n8n and verify that the following workflows are available:

- Customer Retention Automation
- Retention Approval

The exported workflow IDs, subworkflow references, and credential
IDs are aligned. No manual workflow or credential configuration
is required after a successful fresh installation.

### Import Safety

The `--overwrite` flag explicitly confirms that workflows with
matching IDs may be overwritten.

When `--provision-credential` is used, an existing credential with
the same ID may also be overwritten.

Back up customized workflows and persistent data before reimporting.

The import is not transactional and does not automatically restore
previous workflow definitions if an import fails.

## 5. Verify the Installation

Open the dashboard and n8n editor to verify that both services
are accessible.

The application should contain the initialized simulation data,
but no retention cases or email jobs before the first workflow
execution.

The acceptance CLI can verify installation readiness and API
authentication.

See [Testing and Acceptance](testing.md) for the available checks.

## Subsequent Starts

The credential and workflows persist in the n8n Docker volume.

For subsequent application starts, use:

```bash
docker compose up -d
```

There is no need to repeat the workflow import after every restart.

To deliberately reimport the workflow definitions without replacing
the existing credential:

```bash
bash scripts/setup_n8n.sh --overwrite
```

## Data and Persistence

Two separate Docker volumes persist application data:

| Volume | Content |
|---|---|
| `retention_data` | Synthetic customers, churn simulation, retention cases, approval state, and simulated email jobs |
| `n8n_data` | n8n configuration, workflows, credentials, and execution history |

Normal container restarts preserve these volumes.

To stop the application without removing its containers or data:

```bash
docker compose stop
```

To remove the containers while preserving persistent data:

```bash
docker compose down
```

To completely remove the application, including persistent data:

```bash
docker compose down -v
```

**Warning:** The `-v` option permanently removes the volumes and
their data for the current Compose project, including n8n
configuration, credentials, and execution history.

The isolated E2E environment uses separate Docker volumes and
ports. See [Testing and Acceptance](testing.md).

## Next Steps

- [Running the Demo](usage.md)
- [Security](security.md)
- [Reliability and Recovery](reliability.md)
- [Testing and Acceptance](testing.md)
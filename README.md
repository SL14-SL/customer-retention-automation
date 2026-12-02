
# Customer Retention Automation

An end-to-end customer retention automation demo using **Python, FastAPI, n8n, SQLite, and Streamlit**.

The project simulates customer churn risk over time, recommends retention actions, automates outreach workflows, routes discount offers through human approval, and visualizes the results in an interactive dashboard.

All customer records are synthetic. No real emails are sent, and no trained churn prediction model is required.

## Dashboard Preview

![Customer Retention Dashboard](docs/images/dashboard-overview.png)

The dashboard provides an overview of retention activities across three simulation rounds, including 863 processed retention cases, discount approval outcomes, and simulated customer outreach.

Screenshots show a completed demonstration run using synthetic customer data and simulated retention actions.

### Project Case Studies

- [English case study (PDF)](docs/customer-retention-automation-case-study-en.pdf)
- [Deutsche Projektübersicht (PDF)](docs/customer-retention-automation-case-study-de.pdf)

## Features

### Retention Automation

- **Synthetic customer simulation:** Generate 300 reproducible customer records with baseline churn probabilities.
- **Recurring risk evaluations:** Evaluate customers at days 0, 30, and 60.
- **Simulated churn:** Track customer cancellations and exclude churned customers from future evaluations.
- **Retention decisions:** Assign `no_action`, `send_email`, or `offer_discount` based on simulated risk.
- **Configurable n8n workflows:** Process retention cases using configurable evaluation rounds and discount proposals.
- **Human approval:** Route discount proposals through explicit approval or rejection decisions.
- **Email simulation:** Generate and process email jobs without contacting real customers.
- **Operational dashboard:** Explore customer risk, retention cases, approval decisions, and email history.

### Reliability and Security

- **Idempotent processing:** Repeated workflow executions do not create duplicate retention cases or email jobs.
- **Controlled retries:** Handle temporary API failures using bounded retries and request timeouts.
- **Persistent workflow state:** Resume eligible incomplete processing steps without repeating completed actions.
- **Protected approval links:** Use signed n8n forms with configurable expiration times.
- **Approval recovery:** Recover expired or manually terminated approval executions while preventing stale decisions.
- **API authentication:** Protect retention and simulation endpoints with a shared API key.
- **Persistent storage:** Preserve application and workflow state across normal container restarts.

### Deployment and Verification

- **Reproducible deployment:** Run the application using Docker Compose.
- **Automated credential provisioning:** Validate configuration and import aligned credentials and workflow definitions.
- **Isolated testing environment:** Verify fresh installations without affecting the main demo.
- **Acceptance CLI:** Validate installation readiness, processing consistency, approval outcomes, and idempotency.
- **Automated quality checks:** Verify application behavior with pytest, Ruff, and GitHub Actions.

## Architecture

```text
Synthetic Customer Generator
            |
            v
      SQLite Database
            |
            v
   Churn Risk Simulation
     (Day 0 / 30 / 60)
            |
            v
         FastAPI
            |
      +-----+------+
      |            |
      v            v
     n8n        Streamlit
      |          Dashboard
      v
 Retention Actions
      |
      +-- no_action ------> Complete case
      |
      +-- send_email -----> Simulate email delivery
      |
      +-- offer_discount -> Human approval
                               |
                         +-----+-----+
                         |           |
                      Approved    Rejected
                         |           |
                   Simulate email   Record
                         |          rejection
                      Complete
```

The FastAPI application manages the simulation data and retention case lifecycle. n8n orchestrates the retention workflows, while Streamlit provides a read-only dashboard.

### n8n Workflow

![Customer Retention Automation Workflow](docs/images/n8n-main-workflow.png)

The main workflow validates its configuration, retrieves evaluated
customers, and routes retention cases to the appropriate action.

Discount processing includes duplicate prevention, dispatch recovery,
and resumption of incomplete email processing.

[View detailed discount processing workflow](docs/images/n8n-discount-approval-detail.png)

### Human Approval Workflow

![Human Approval Workflow](docs/images/n8n-approval-workflow.png)

The approval subworkflow registers signed approval links, waits for
an explicit decision, and handles approval, rejection, and expiration.

Approved proposals trigger simulated email processing. Rejected or
expired proposals do not trigger email delivery.

## Technology Stack

| Component | Technology |
|---|---|
| Backend API | Python 3.12, FastAPI |
| Workflow automation | n8n 2.48.7 |
| Dashboard | Streamlit, pandas, Altair |
| Database | SQLite |
| Environment management | uv |
| Testing | pytest, Ruff |
| Deployment | Docker Compose |
| CI | GitHub Actions |

## Quick Start

### Prerequisites

- Docker and Docker Compose
- Git
- Bash
- Python 3
- A web browser

Python 3 and Bash are required for the installation helper.

uv is required for local development, automated tests, the approval
simulation helper, and the acceptance CLI.

On Windows, running the installation commands through WSL is recommended.

### 1. Clone the repository

```bash
git clone https://github.com/SL14-SL/customer-retention-automation.git
cd customer-retention-automation
```

### 2. Configure API authentication

The Docker Compose deployment uses API-key authentication to protect
all retention and simulation data endpoints. The health endpoint does not require authentication.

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

The available configuration settings are:

| Variable | Required | Default | Description |
|---|---|---|---|
| `RETENTION_API_KEY` | Yes | None | Shared API authentication key |
| `RETENTION_APPROVAL_TTL_SECONDS` | No | `259200` | Approval validity period in seconds (72 hours) |

The API key must not be empty or use a known placeholder value.
The approval validity period must be a positive integer.

The `.env` file is excluded from version control and Docker build
contexts. Keep the generated API key private.

Use the same configuration when starting the application and
provisioning the n8n credential.

### 3. Start the application

Start the Docker Compose services:

```bash
docker compose up --build -d
```

Docker Compose starts the following services:

| Service | URL |
|---|---|
| FastAPI documentation | http://localhost:8001/docs |
| Streamlit dashboard | http://localhost:8504 |
| n8n | http://localhost:5679 |

An initialization service automatically creates 300 synthetic customers and generates three simulation rounds.

To inspect the services:

```bash
docker compose ps -a
```

The `init-demo` service should finish with exit code 0.

The API should report a healthy status.

### 4. Set up n8n

Open http://localhost:5679 and complete the initial n8n
owner-account setup.

Once the account has been created, initialize the API credential
and import both workflows:

```bash
bash scripts/setup_n8n.sh --provision-credential --overwrite
```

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

#### Import safety

The `--overwrite` flag explicitly confirms that workflows with
matching IDs may be overwritten.

When `--provision-credential` is used, an existing credential with
the same ID may also be overwritten.

Back up customized workflows and persistent data before reimporting.
The import is not transactional and does not automatically restore
previous workflow definitions if an import fails.

#### Subsequent starts

The credential and workflows persist in the n8n Docker volume.

For subsequent application starts, use:

```bash
docker compose up -d
```

There is no need to repeat the import after every restart.

To deliberately reimport the workflow definitions without replacing
the existing credential:

```bash
bash scripts/setup_n8n.sh --overwrite
```

## Running the Demo

### 1. Configure the retention workflow

Open the `Customer Retention Automation` workflow in n8n.

The `Simulation Config` node provides two configuration parameters:

| Parameter | Default | Description |
|---|---|---|
| `round_id` | `day-000` | Evaluation round to process |
| `proposed_discount_percent` | `10` | Proposed retention discount in percent |

The available simulation rounds are:

| Round | Day | Active customers |
|---|---:|---:|
| `day-000` | 0 | 300 |
| `day-030` | 30 | 287 |
| `day-060` | 60 | 276 |

These counts are produced by the default deterministic simulation
configuration.

The workflow validates its configuration before retrieving customer
evaluations or creating retention cases.

Discount proposals must be greater than 0 and no greater than 100
percent.

Changes to the configured discount apply to newly registered
proposals. Reprocessing an existing case does not overwrite its
previously registered discount or approval decision.

### 2. Execute the retention workflow

Run the main n8n workflow.

The workflow retrieves evaluated customers from FastAPI and applies the corresponding retention action:

- **No action:** Create and complete the retention case without outreach.
- **Send email:** Create a case, generate an email job, and simulate delivery.
- **Offer discount:** Create a case and initiate the human-approval subworkflow.

Each customer can have a separate retention case for each simulation round.

### 3. Process discount approvals

Discount proposals are registered with a unique n8n approval execution.

You can review them manually through the approval forms or simulate decisions using the provided helper script.

![Retention Discount Approval Form](docs/images/n8n-approval-form.png)

The approval form displays the proposed discount, synthetic churn
risk, and expiration time. A decision must be explicitly selected
before submitting the form.

The approval simulation helper targets the main demo environment
and its local Docker containers.

Install the local development dependencies and load the API
configuration:

```bash
uv sync --locked --dev

set -a
source .env
set +a
```

Preview the planned decisions:

```bash
uv run python scripts/simulate_retention_approvals.py \
  --round day-000
```

Submit the simulated decisions:

```bash
uv run python scripts/simulate_retention_approvals.py \
  --round day-000 \
  --apply
```

By default, decisions are generated deterministically with an approximate 70% approval rate.

To test one approval first:

```bash
uv run python scripts/simulate_retention_approvals.py \
  --round day-000 \
  --apply \
  --limit 1
```

The script submits decisions through the existing signed n8n approval forms and verifies the resulting case status through FastAPI.

Repeat the workflow execution and approval simulation for `day-030` and `day-060`.

#### Approval Monitoring

![Discount Approval Decisions](docs/images/dashboard-approvals.png)

The dashboard tracks discount proposals, approval and rejection decisions, and individual case histories.

### 4. Review the dashboard

Open http://localhost:8504.

The dashboard contains five views:

| View | Description |
|---|---|
| Overview | Population, churn, retention actions, and approval results |
| Retention Cases | Searchable history of retention cases and statuses |
| Approval Decisions | Discount proposals, approvals, rejections, and pending decisions |
| Email Outbox | Simulated email jobs, statuses, and message previews |
| Customer History | Individual churn-risk evaluations and retention actions |

The dashboard reads data from FastAPI and updates as cases progress through the workflows.

#### Customer History

![Individual Customer History](docs/images/dashboard-customer-history.png)

Individual customer histories show simulated churn-risk changes, evaluation results, and retention workflow actions across multiple rounds.

## API

Interactive API documentation is available at:

http://localhost:8001/docs

Example endpoints:

| Endpoint | Purpose |
|---|---|
| `GET /health` | Application health |
| `GET /retention/churn-simulation/overview` | Simulation summary |
| `GET /retention/churn-simulation/customers` | Evaluated customers |
| `GET /retention/churn-simulation/customers/{customer_id}` | Customer risk history |
| `GET /retention/churn-simulation/rounds/{round_id}/customers` | Evaluations for a specific round |
| `POST /retention/round-cases` | Create a retention case |
| `GET /retention/round-cases` | List retention cases |
| `GET /retention/round-email-jobs` | List simulated email jobs |

Additional endpoints manage discount approvals, decisions, email creation, simulated delivery, and dispatch failures.

Example:

```bash
set -a
source .env
set +a

curl \
  -H "X-API-Key: ${RETENTION_API_KEY}" \
  http://localhost:8001/retention/churn-simulation/overview
```

## Local Development

Install the dependencies:

```bash
uv sync --locked --dev
```

Run formatting checks:

```bash
uv run ruff format --check src tests scripts retention_dashboard.py
```

Run linting:

```bash
uv run ruff check src tests scripts retention_dashboard.py
```

Run tests:

```bash
uv run pytest -q
```

Tests use isolated temporary SQLite databases and do not modify the running Docker demo.

## Isolated End-to-End Testing

A separate Docker Compose configuration allows testing a fresh
installation without affecting the main demo.

Complete the environment configuration described in the Quick Start
before starting the isolated environment.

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

Open http://localhost:5680 and create the initial n8n owner account.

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

To reimport workflows without replacing the credential:

```bash
bash scripts/setup_n8n.sh --e2e --overwrite
```

To stop and remove the isolated containers while preserving their
persistent data:

```bash
docker compose -p retention-e2e-check \
  -f compose.yaml \
  -f compose.e2e.yaml \
  down
```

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

## Acceptance Checks

The project includes a reusable, read-only acceptance CLI for
verifying installation readiness, workflow processing, approval
consistency, and idempotency.

### Usage

Install the development dependencies and load the API configuration:

```bash
uv sync --locked --dev

set -a
source .env
set +a
```

The following commands target the isolated E2E environment.
Omit `--e2e` to verify the main demo.

| Command | Purpose |
|---|---|
| `preflight` | Verify service availability, authentication, and evaluation data |
| `round` | Verify processed cases against customer evaluations |
| `approval` | Verify approval states and simulated email consistency |
| `snapshot` | Capture record counts and SHA-256 fingerprints |
| `compare` | Detect changes against a previously captured state |

Example:

```bash
uv run python scripts/check_acceptance.py --e2e preflight

uv run python scripts/check_acceptance.py --e2e round --round day-000

uv run python scripts/check_acceptance.py --e2e approval
```

### Idempotency Verification

Capture the current state:

```bash
uv run python scripts/check_acceptance.py --e2e snapshot
```

Execute the same workflow again and compare the resulting state:

```bash
uv run python scripts/check_acceptance.py --e2e compare
```

Snapshots contain only record counts, metadata, and SHA-256
fingerprints, not raw customer records, email content, or credentials.

The CLI reports individual PASS/FAIL results and returns a non-zero
exit code if a check fails.

Run checks after workflow execution has completed, without concurrent
workflow processing or approval decisions.

### Automated Tests

The acceptance CLI is covered by 64 automated tests using mocked
HTTP responses. No running Docker services are required.

```bash
uv run pytest tests/test_acceptance.py -q
```

## Data and Persistence

Two separate Docker volumes persist application data:

| Volume | Content |
|---|---|
| `retention_data` | Synthetic customers, churn simulation, retention cases, and simulated email jobs |
| `n8n_data` | n8n configuration, workflows, credentials, and execution history |

Normal container restarts preserve these volumes.

**Warning:** Running `docker compose down -v` permanently removes the volumes and their data for this Compose project, including the n8n configuration and execution history.

## Demo Scope and Assumptions

This project is a self-contained demonstration of an automated customer retention workflow.

The following design choices keep the demonstration reproducible and independent of external services:

- **Synthetic customer data:** The simulation uses 300 fictional customers and contains no real customer information.
- **Synthetic churn-risk scores:** Customer risk probabilities are generated for demonstration purposes rather than produced by a trained machine learning model.
- **Simulated customer cancellations:** Churn events are generated deterministically to demonstrate customer lifecycle changes across simulation rounds.
- **Simulated customer communication:** Email jobs are created and processed without contacting an external email provider.
- **Demonstration retention policies:** Retention actions and discount proposals follow predefined rules rather than experimentally validated intervention strategies.
- **Simulated approval decisions:** Human approval workflows can be demonstrated interactively or processed using reproducible simulated decisions.

These characteristics are intentional design choices rather than missing implementation features.

The simulation demonstrates workflow orchestration, state management, approval handling, and customer lifecycle tracking. It does not establish the predictive accuracy of a trained churn model or measure the causal impact of retention interventions.

## API Security

The application implements API-key authentication for all retention and
simulation data endpoints, including read and write operations.

When `RETENTION_API_KEY` is configured, all business data requests
require a valid `X-API-Key` header.

| Request | Expected response |
|---|---|
| `GET /health` without authentication | HTTP 200 |
| Retention request without an API key | HTTP 401 |
| Retention request with an invalid API key | HTTP 401 |
| Retention request with a valid API key | Processed normally |
| POST request with a valid API key and invalid payload | HTTP 422 |

The Docker Compose configuration requires an API key. For local
development and automated testing, the application can also run without
authentication when no key is configured.

All published Docker Compose ports are bound to localhost.

### n8n integration

n8n authenticates all retention API requests using a shared Header Auth
credential.

The credential is automatically provisioned during initial setup and
referenced by both imported workflows.

The API key is read from the local `.env` file and is not included in
the workflow JSON exports.

### Dashboard integration

The Streamlit dashboard receives the API key through its environment
configuration and includes it in requests to FastAPI.

The dashboard is intended for trusted local access. API-key
authentication does not replace individual user authentication or
role-based authorization.

### Approval Security

Discount proposals are associated with individual n8n approval
executions and protected by signed approval form URLs.

The approval mechanism includes:

- Explicit approval or rejection without a preselected decision.
- Execution-specific approval link registration.
- Configurable approval expiration, with a default of 72 hours.
- Validation of the registered execution ID before accepting a decision.
- Rejection of expired or revoked approval executions.
- Idempotent handling of repeated decisions and email processing.

Approval expiration is enforced by both the workflow and the backend.
Repeated registration of an existing approval does not extend its
validity period.

Signed approval URLs must be treated as confidential bearer links.
Possession of a valid link does not establish the identity of the
person submitting the decision.

Production deployments requiring individual approval accountability
must introduce authenticated approval access and appropriate
authorization controls.

### Approval simulation

When running the approval simulation script locally, load the API key
into the process environment first:

```bash
set -a
source .env
set +a
```

The script includes the API key only in retention API requests.
The key is not sent to n8n approval forms.

The complete configuration procedure is described in the
[Quick Start](#quick-start).

## Workflow Reliability and Recovery

The automation separates retention case creation, approval
registration, decision processing, email job creation, and simulated
delivery into individually persisted processing steps.

### Idempotent Processing

Each retention case is identified by its evaluation round and
customer ID. Email jobs are uniquely associated with their retention
case.

Repeated workflow execution preserves existing decisions and
completed actions rather than creating duplicate records.

Eligible incomplete processing steps can be resumed by executing
the corresponding evaluation round again.

### Failure Handling

HTTP requests use bounded timeouts and controlled retries where
appropriate.

Approval dispatch failures are recorded as persistent case states.
Temporary API failures and repeated workflow executions have been
verified in the isolated test environment.

### Approval Recovery

Expired or manually terminated approval executions can be recovered
through the dedicated API endpoint:

`POST /retention/round-cases/{case_id}/recover-approval`

Recovery requires the expected approval execution ID and an explicit
recovery reason.

The backend revokes the previous approval registration before
allowing a replacement execution to be registered.

Previously revoked executions cannot register again or submit
decisions for the recovered case.

Recovery of manually terminated executions requires operator
verification that the original n8n execution is no longer active.
The backend does not independently verify n8n execution termination.

### Verification

The reliability mechanisms are covered by automated tests and
practical integration scenarios, including:

- Repeated workflow execution.
- Temporary API unavailability.
- Invalid API credentials.
- Container restarts and persistent state.
- Interrupted approval processing.
- Expired and revoked approval executions.
- Fresh installation and credential provisioning.

These checks verify the local automation lifecycle and simulated
email processing. They do not establish exactly-once delivery
guarantees for external communication providers.

## Production Considerations

The application demonstrates a production-oriented automation
architecture in a reproducible local environment using synthetic
customer data and simulated email delivery.

It includes persistent processing state, API authentication,
controlled retries, approval expiration, recovery mechanisms,
idempotent processing, and repeatable acceptance checks.

Deployments involving real customer data or external services
require additional environment-specific measures:

- **Identity and authorization:** Individual user authentication,
  role-based access, and authenticated approval decisions.
- **Secure infrastructure:** HTTPS, restricted network access,
  managed secrets, and controlled dependency updates.
- **Data infrastructure:** Appropriate database selection,
  schema migrations, backups, and tested restoration procedures.
- **Operational monitoring:** Centralized logging, metrics,
  alerting, and documented incident response.
- **External integrations:** CRM and email provider integration,
  delivery status tracking, and provider-specific idempotency
  mechanisms.
- **Data protection:** Customer-specific retention policies,
  access restrictions, and applicable privacy requirements.
- **Business validation:** Validated churn predictions,
  retention policies, and measurement of intervention effectiveness.

The existing components provide a foundation for customer-specific
implementations without requiring the demonstration to depend on
external production systems.

## Related Project

This project focuses on the operational side of customer retention: transforming churn-risk scores into automated workflows, human approval decisions, and customer outreach.

For a complementary implementation of the machine learning lifecycle, see:

**[MLOps Churn Prediction](https://github.com/SL14-SL/mlops-churn-prediction)**

That project demonstrates model training, churn prediction, evaluation, deployment, monitoring, and model lifecycle management.

Together, the two projects illustrate complementary components of an ML-driven customer retention architecture:

- **MLOps Churn Prediction:** Producing, deploying, and monitoring churn predictions.
- **Customer Retention Automation:** Processing churn-risk scores and coordinating retention actions.

The projects are independent implementations and are not directly integrated.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.

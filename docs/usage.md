# Running the Demo

This guide describes how to execute retention workflows, process
discount approvals, review the dashboard, and access the API.

Complete the [installation procedure](setup.md) before running
the demo.

## 1. Configure the Retention Workflow

Open the `Customer Retention Automation` workflow in n8n:

http://localhost:5679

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

Discount proposals must be greater than 0 and no greater than
100 percent.

Changes to the configured discount apply to newly registered
proposals. Reprocessing an existing case does not overwrite its
previously registered discount or approval decision.

## 2. Execute the Retention Workflow

![Customer Retention Automation Workflow](images/n8n-main-workflow.png)

Run the main workflow manually in n8n.

The workflow retrieves evaluated customers from FastAPI and applies
the corresponding retention action:

| Action | Processing |
|---|---|
| `no_action` | Create and complete the retention case without outreach |
| `send_email` | Create a case, generate an email job, and simulate delivery |
| `offer_discount` | Create a case and initiate the human-approval subworkflow |

Each customer can have a separate retention case for each
simulation round.

Discount approval executions are started asynchronously. Their
registration may complete shortly after the main workflow.

### Discount Processing

![Discount Processing Workflow](images/n8n-discount-approval-detail.png)

The discount processing branch distinguishes between new cases,
existing approval registrations, failed dispatches, completed
cases, and eligible incomplete email processing.

See [Reliability and Recovery](reliability.md) for additional
information.

## 3. Process Discount Approvals

![Human Approval Workflow](images/n8n-approval-workflow.png)

Discount proposals are registered with a unique n8n approval
execution.

You can review them manually through their signed approval forms
or simulate decisions using the provided helper script.

### Manual Approval

Open the [Retention Dashboard](http://localhost:8504) and
navigate to **Retention Cases**.

![Pending Discount Approval](images/dashboard-retention-cases-approval-button.png)

1. Locate the **Pending approvals** section.
2. Select a pending discount offer.
3. Review the customer ID, churn risk, proposed discount,
   and approval expiration.
4. Click **Open approval form**.
5. Select **approved** or **rejected** in the n8n form.
6. Submit the decision.
7. Return to the dashboard and click **Refresh**.

The approval form opens in a separate browser tab.

The pending approval selector respects the current customer,
simulation round, action, and status filters.

The section is hidden when no pending discount offers match
the selected filters.

If an approval form is still being prepared, has expired,
or is no longer available, the dashboard displays a message
instead of an active approval button.

### n8n Approval Form

![Retention Discount Approval Form](images/n8n-approval-form.png)

The approval form displays:

- Customer identifier.
- Retention case identifier.
- Simulation round.
- Synthetic churn risk.
- Proposed discount.
- Approval expiration time in UTC.

A decision must be explicitly selected before submitting the form.

Approved proposals trigger simulated email processing.

Rejected proposals are recorded without creating an email job.

Expired approval executions do not trigger email processing and
require controlled recovery before a replacement approval can
be registered.

See [Approval Security](security.md#approval-security) for more
information.

### Approval Simulation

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

Without `--apply`, the script performs a dry run and does not
submit approval forms.

To test a single approval decision first:

```bash
uv run python scripts/simulate_retention_approvals.py \
  --round day-000 \
  --apply \
  --limit 1
```

Submit the remaining simulated decisions:

```bash
uv run python scripts/simulate_retention_approvals.py \
  --round day-000 \
  --apply
```

By default, decisions are generated deterministically with an
approximate 70% approval rate.

The script submits decisions through the existing signed n8n
approval forms and verifies the resulting case status through
FastAPI.

### Additional Evaluation Rounds

Repeat the main workflow execution and approval processing for:

- `day-030`
- `day-060`

The complete default simulation contains 863 retention cases
across the three evaluation rounds.

## 4. Review the Dashboard

Open http://localhost:8504.

The dashboard reads data from FastAPI and updates as cases
progress through the workflows.

### Overview

![Customer Retention Dashboard](images/dashboard-overview.png)

The overview summarizes customer population, simulated churn,
retention activities, and approval outcomes.

### Available Views

| View | Description |
|---|---|
| Overview | Population, churn, retention actions, and approval results |
| Retention Cases | Searchable case history, pending discount approvals, and CSV export |
| Approval Decisions | Discount proposals, approvals, rejections, and pending decisions |
| Email Outbox | Simulated email jobs, statuses, and message previews |
| Customer History | Individual churn-risk evaluations and retention actions |

### Approval Decisions

![Discount Approval Decisions](images/dashboard-approvals.png)

The approval view provides an overview of discount proposals,
approval outcomes, and individual case histories.

### Customer History

![Individual Customer History](images/dashboard-customer-history.png)

Individual customer histories show simulated churn-risk changes,
evaluation results, and retention workflow actions across
multiple rounds.

All screenshots show synthetic customer data.

## 5. Access the API

Interactive API documentation is available at:

http://localhost:8001/docs

The API exposes simulation data, retention cases, approval
operations, and simulated email processing.

### Example Endpoints

| Endpoint | Purpose |
|---|---|
| `GET /health` | Application health |
| `GET /retention/churn-simulation/overview` | Simulation summary |
| `GET /retention/churn-simulation/customers` | Evaluated customers |
| `GET /retention/churn-simulation/customers/{customer_id}` | Customer risk history |
| `GET /retention/churn-simulation/rounds/{round_id}/customers` | Evaluations for a specific round |
| `POST /retention/round-cases` | Create a retention case |
| `GET /retention/round-cases/{case_id}/approval-link` | Retrieve the active approval form for an eligible discount case |
| `GET /retention/round-cases` | List retention cases |
| `GET /retention/round-email-jobs` | List simulated email jobs |

Additional endpoints manage approval registration, decisions,
email creation, simulated delivery, dispatch failures, and
approval recovery.

### Authenticated API Request

Load the local API configuration:

```bash
set -a
source .env
set +a
```

Retrieve the simulation overview:

```bash
curl \
  -H "X-API-Key: ${RETENTION_API_KEY}" \
  http://localhost:8001/retention/churn-simulation/overview
```

See [Security](security.md) for authentication requirements.

## Verify the Results

The acceptance CLI can verify processed evaluation rounds,
approval outcomes, email consistency, and idempotency.

See [Testing and Acceptance](testing.md).
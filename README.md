# Customer Retention Automation

[![CI](https://github.com/SL14-SL/customer-retention-automation/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/SL14-SL/customer-retention-automation/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://docs.docker.com/compose/)

An end-to-end customer retention automation demo using
**Python, FastAPI, n8n, SQLite, and Streamlit**.

The project demonstrates how customer churn-risk scores can be
translated into automated retention actions, human approval
decisions, and traceable customer outreach.

It combines configurable workflow automation with persistent
processing state, controlled retries, approval recovery,
and repeatable acceptance checks.

All customer records are synthetic. No real emails are sent,
and no trained churn prediction model is required.

## Business Value

Customer retention often involves repetitive manual work:
reviewing customer risk scores, deciding on appropriate actions,
requesting discount approvals, and preparing customer communications.

This project demonstrates how these activities can be automated
while keeping important business decisions under human control.

- **Less manual work:** Automatically process customer risk scores
  and prepare appropriate retention actions.
- **Human control:** Require explicit approval before offering
  customer discounts.
- **Reliable processing:** Prevent duplicate actions and safely
  resume eligible interrupted processes.
- **Full transparency:** Track customer histories, approval
  decisions, and communication records in one dashboard.
- **Repeatable deployment:** Set up and verify the application
  using documented installation and testing procedures.

The solution can serve as a foundation for customer-specific
automation workflows and integrations with existing business systems.

## Dashboard Preview

![Customer Retention Dashboard](docs/images/dashboard-overview.png)

The dashboard visualizes retention activities, customer risk,
approval decisions, and simulated customer communication.

The completed demonstration includes:

| Metric | Value |
|---|---:|
| Synthetic customers | 300 |
| Evaluation rounds | 3 |
| Processed retention cases | 863 |
| Discount proposals | 180 |

The same customer can have a separate retention case in each
evaluation round.

### Human-in-the-Loop Approval

![Pending Discount Approval](docs/images/dashboard-retention-cases-approval-button.png)

Pending discount offers can be reviewed directly from the
Retention Cases view. Each eligible offer provides access to
its individual, time-limited n8n approval form.

Review customer churn risk and proposed discounts before
approving or rejecting an offer. Approved offers automatically
trigger simulated email processing, while rejected offers are
recorded without generating a discount email.

### Project Case Studies

- [English Case Study (PDF)](docs/customer-retention-automation-case-study-en.pdf)
- [Deutsche Case Study (PDF)](docs/customer-retention-automation-case-study-de.pdf)

## Features

### Retention Automation

- Reproducible customer and churn-risk simulation.
- Configurable evaluation rounds and discount proposals.
- Automated retention decisions and customer outreach.
- Human approval or rejection of discount offers.
- Dashboard-based access to pending approval forms.
- Interactive dashboard with case and customer histories.
- Searchable retention cases and CSV exports.

### Reliability and Security

- Idempotent case and email job processing.
- Persistent processing state and controlled recovery.
- Bounded HTTP retries and request timeouts.
- Signed approval links with configurable expiration.
- Approval URL validation and execution consistency checks.
- Recovery of expired or terminated approval executions.
- API-key authentication and automated credential provisioning.

### Deployment and Verification

- Reproducible Docker Compose installation.
- Persistent application and n8n data.
- Isolated end-to-end testing environment.
- Read-only acceptance CLI with five verification modes.
- 463 automated tests, Ruff, and GitHub Actions.

## Architecture

```mermaid
flowchart TD
    A[Synthetic Customer Generator] --> B[Churn Risk Simulation]
    B --> C[(SQLite Database)]
    C <--> D[FastAPI]
    D <--> E[n8n Automation]
    D --> F[Streamlit Dashboard]
    E --> G{Retention Action}

    G -->|No action| H[Complete Case]
    G -->|Customer outreach| I[Simulate Email]
    G -->|Discount offer| J{Human Approval}

    J -->|Approved| I
    J -->|Rejected| K[Record Rejection]
    J -->|Expired| L[Await Recovery]

    I --> H

    classDef infrastructure fill:#E8F0ED,stroke:#8BA99E,color:#123B35
    classDef automation fill:#D8F3E8,stroke:#00866E,color:#123B35
    classDef success fill:#00866E,stroke:#006B58,color:#FFFFFF
    classDef terracotta fill:#F3E2DC,stroke:#BF735F,color:#633C32
    classDef pending fill:#FFF2D6,stroke:#C9A04A,color:#70591E

    class A,B,C,D,F infrastructure
    class E,G,J automation
    class H,I success
    class K terracotta
    class L pending
```

FastAPI manages simulation data and the retention case lifecycle.
n8n orchestrates retention actions, while Streamlit provides an
operational dashboard with direct access to signed approval forms.
Approval decisions are submitted through n8n.

## Workflow Automation

### Customer Retention Workflow

![Customer Retention Automation Workflow](docs/images/n8n-main-workflow.png)

The main workflow validates its configuration, retrieves evaluated
customers, and routes retention cases to the appropriate action.

Discount processing includes duplicate prevention, dispatch recovery,
and resumption of incomplete email processing.

[View detailed discount processing workflow](docs/images/n8n-discount-approval-detail.png)

### Human Approval Workflow

![Human Approval Workflow](docs/images/n8n-approval-workflow.png)

The approval subworkflow registers signed approval links, waits
for an explicit decision, and handles approval, rejection,
and expiration.

Approved proposals trigger simulated email processing. Rejected
or expired proposals do not trigger email delivery.

[View approval form](docs/images/n8n-approval-form.png)

## Technology Stack

| Component | Technology |
|---|---|
| Backend API | Python 3.12, FastAPI |
| Workflow automation | n8n 2.48.7 |
| Dashboard | Streamlit, pandas, Altair |
| Database | SQLite |
| Environment management | uv |
| Testing and quality | pytest, Ruff |
| Deployment | Docker Compose |
| CI | GitHub Actions |

## Quick Start

### Prerequisites

Docker, Docker Compose, Git, Bash, Python 3, and a web browser.

On Windows, WSL is recommended.

### 1. Clone and configure

```bash
git clone https://github.com/SL14-SL/customer-retention-automation.git
cd customer-retention-automation

cp -n .env.example .env
chmod 600 .env

python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

Set `RETENTION_API_KEY` in `.env` to the generated value.

### 2. Start the application

```bash
docker compose up --build -d
docker compose ps -a
```

The initialization service creates the synthetic customers
and evaluation rounds automatically.

| Service | URL |
|---|---|
| FastAPI documentation | http://localhost:8001/docs |
| Streamlit dashboard | http://localhost:8504 |
| n8n | http://localhost:5679 |

### 3. Configure n8n

Open n8n and complete the initial owner-account setup.

Import the API credential and both workflows:

```bash
bash scripts/setup_n8n.sh --provision-credential --overwrite
```

This command is intended for initial installation or deliberate
reimport. Existing workflows and credentials with matching IDs
may be overwritten.

### 4. Run the demo

Open `Customer Retention Automation` in n8n.

Use the default configuration (`day-000`, 10% proposed discount)
and execute the workflow.

Review discount proposals and explore the resulting cases
in the Streamlit dashboard.

See the [installation guide](docs/setup.md) and
[usage guide](docs/usage.md) for detailed instructions.

## Documentation

| Guide | Content |
|---|---|
| [Installation and Configuration](docs/setup.md) | Environment setup, Docker, credentials, and persistence |
| [Running the Demo](docs/usage.md) | Simulation rounds, approval processing, dashboard, and API |
| [Security](docs/security.md) | API authentication, signed approval links, and access boundaries |
| [Reliability and Recovery](docs/reliability.md) | Idempotency, retries, failure handling, and approval recovery |
| [Testing and Acceptance](docs/testing.md) | Isolated testing environment and acceptance CLI |
| [Local Development](docs/development.md) | Dependencies, formatting, linting, and automated tests |

## Reliability and Verification

The implementation has been verified through automated tests
and practical integration scenarios, including:

- Fresh installation and credential provisioning.
- Repeated workflow execution without duplicate records.
- Temporary API unavailability and invalid credentials.
- Container restarts and persistent state.
- Approval expiration and controlled recovery.
- Approval and rejection processing.
- State comparison using SHA-256 fingerprints.

See [Reliability and Recovery](docs/reliability.md) and
[Testing and Acceptance](docs/testing.md).

## Demo Scope

The project demonstrates a production-oriented automation
architecture using synthetic data and simulated email delivery.

It does not establish churn-model accuracy or the causal
effectiveness of retention interventions.

Deployments involving real customers require environment-specific
authentication, authorization, secure infrastructure, backups,
monitoring, privacy controls, and external system integrations.

Real email delivery also requires provider-specific duplicate
prevention and delivery tracking.

See [Security](docs/security.md) and
[Production Considerations](docs/reliability.md#production-considerations).

## Related Project

**[MLOps Churn Prediction](https://github.com/SL14-SL/mlops-churn-prediction)**

The two projects illustrate complementary components of an
ML-driven customer retention architecture:

- **MLOps Churn Prediction:** Model training, evaluation,
  prediction, deployment, and monitoring.
- **Customer Retention Automation:** Processing churn-risk scores,
  coordinating retention actions, and handling human approvals.

The projects are independent implementations and are not directly
integrated.

## Usage

This repository is provided for portfolio, demonstration
and evaluation purposes.

Local execution for technical evaluation is permitted.

Commercial use, redistribution and incorporation into
third-party products require prior written permission,
except where otherwise permitted by applicable law
or existing license rights.

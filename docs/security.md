# Security

This document describes the security mechanisms implemented in
the local Customer Retention Automation demo and their boundaries.

For installation and credential configuration, see
[Installation and Configuration](setup.md).

## API Authentication

The application implements API-key authentication for all
retention and simulation data endpoints, including read and
write operations.

When `RETENTION_API_KEY` is configured, all business data requests
require a valid `X-API-Key` header.

| Request | Expected response |
|---|---|
| `GET /health` without authentication | HTTP 200 |
| Retention request without an API key | HTTP 401 |
| Retention request with an invalid API key | HTTP 401 |
| Retention request with a valid API key | Processed normally |
| POST request with a valid API key and invalid payload | HTTP 422 |

The Docker Compose configuration requires an API key.

For local development and automated testing, the application
can also run without authentication when no key is configured.

The unauthenticated development mode is not intended for
deployments involving real customer data.

## Network Access

All published Docker Compose ports are bound to localhost.

The default deployment is intended for trusted local access,
not direct exposure to public networks.

The isolated E2E environment follows the same local-access
approach and uses separate ports.

## Credential Management

The API key is configured through the local `.env` file.

This file is excluded from version control and Docker build
contexts.

The API key is not included in the exported workflow definitions.

The installation helper validates the configured API key and
verifies authentication against the running API before importing
credentials and workflows.

### n8n Integration

n8n authenticates retention API requests using a shared Header
Auth credential.

The credential is automatically provisioned during initial setup
and referenced by both imported workflows.

Reprovisioning may overwrite an existing credential with the
same ID.

### Dashboard Integration

The Streamlit dashboard receives the API key through its
environment configuration and includes it in requests to FastAPI.

The dashboard is intended for trusted local access.

API-key authentication protects backend requests but does not
replace individual dashboard authentication or role-based
authorization.

### Dashboard Approval Access

The dashboard retrieves signed approval URLs through a
dedicated API endpoint:

`GET /retention/round-cases/{case_id}/approval-link`

An approval link is available only when the case:

- Represents a discount offer.
- Has a pending status.
- Has a registered approval URL and execution ID.
- Has not reached its expiration time.
- Has not been revoked.

The endpoint returns `Cache-Control: no-store` to prevent
response caching.

Signed approval URLs are excluded from general case listings,
individual case responses, dashboard tables, and CSV exports.

Before rendering an approval button, the dashboard validates
the response structure, case identifier, approval execution
identifier, and URL destination.

The local URL validator permits the configured demo and E2E
n8n destinations on ports 5679 and 5680. It also checks the
approval form path and the presence of a non-empty signature.

Cryptographic signature verification remains the responsibility
of n8n.

Opening an approval form does not submit a decision.
An explicit approval or rejection is required.

### Approval Simulation

The approval simulation helper reads the API key from the local
process environment.

It includes the key only in retention API requests.

The key is not sent to n8n approval forms.

The helper uses the shared approval URL validator to verify
that form URLs target permitted local n8n destinations.

The simulation helper is configured for the main demo environment.

See [Running the Demo](usage.md) for usage instructions.

## Approval Security

Discount proposals are associated with individual n8n approval
executions and protected by signed approval form URLs.

The approval mechanism includes:

- Explicit approval or rejection without a preselected decision.
- Execution-specific approval link registration.
- Configurable approval expiration, with a default of 72 hours.
- Validation of the registered execution ID before accepting
  a decision.
- Rejection of expired or revoked approval executions.
- Idempotent handling of repeated decisions and email processing.

Approval expiration is enforced by both the workflow and
the backend.

Repeated registration of an existing approval does not extend
its validity period.

### Signed Approval Links

Signed approval URLs must be treated as confidential bearer links.

Possession of a valid link does not establish the identity of
the person submitting the decision.

Do not publish signed approval URLs in screenshots, logs,
documentation, or shared test reports.

Production deployments requiring individual approval
accountability must introduce authenticated approval access
and appropriate authorization controls.

### Expiration and Revocation

Expired approvals cannot be used to submit new decisions.

Controlled recovery revokes the previous approval registration
before a replacement execution can be registered.

Previously revoked executions cannot register again or submit
decisions for the recovered case.

See [Reliability and Recovery](reliability.md#approval-recovery).

## Acceptance Check Data

The acceptance CLI accesses application state through
authenticated, read-only API requests.

Its snapshots contain record counts, environment identifiers,
format metadata, and SHA-256 fingerprints of API records.

Snapshots do not store raw customer records, email content,
API keys, or signed approval URLs.

The fingerprints are intended for state comparison, not for
cryptographic proof of record authenticity.

## Security Boundaries

The current implementation is a local automation demonstration.

Additional measures are required for deployments involving
real customer data or untrusted users, including:

- Individual authentication and role-based authorization.
- HTTPS and appropriate network access controls.
- Managed credentials and secret rotation.
- Authenticated approval access.
- Operational audit logging and security monitoring.
- Appropriate data retention and privacy controls.

The shared API key does not distinguish between service roles,
individual users, and administrative recovery operations.

See [Production Considerations](reliability.md#production-considerations)
for the broader deployment requirements.
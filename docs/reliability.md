# Workflow Reliability and Recovery

The automation separates retention case creation, approval
registration, decision processing, email job creation, and
simulated delivery into individually persisted processing steps.

This design allows eligible incomplete processing steps to be
resumed without repeating completed actions.

## Idempotent Processing

Each retention case is identified by its evaluation round and
customer ID.

Email jobs are uniquely associated with their retention case.

Repeated workflow execution preserves existing decisions and
completed actions rather than creating duplicate records.

The processing logic distinguishes between:

- New retention cases.
- Existing pending cases.
- Registered approval executions.
- Failed approval dispatches.
- Approved or rejected discount proposals.
- Pending email jobs.
- Completed retention cases.

Eligible incomplete processing steps can be resumed by executing
the corresponding evaluation round again.

Changes to the workflow discount configuration do not overwrite
previously registered discount proposals.

## Persistent Processing State

Application state is stored in SQLite and persisted in a
dedicated Docker volume.

n8n configuration, credentials, workflow definitions, and
execution history are persisted separately.

Normal container restarts preserve both data stores.

The application has been tested with container removal and
recreation while preserving the existing volumes.

See [Data and Persistence](setup.md#data-and-persistence).

## Failure Handling

HTTP requests use bounded timeouts and controlled retries
where appropriate.

The configured HTTP request nodes use:

| Setting | Value |
|---|---:|
| Request timeout | 15 seconds |
| Maximum attempts for retry-enabled nodes | 3 |
| Delay between attempts | 2 seconds |

The retry configuration applies where repeating the operation
is appropriate.

Approval dispatch is not blindly retried, as duplicate
subworkflow executions must be avoided.

Approval dispatch failures are recorded as persistent case states.

The workflow can recover eligible failed dispatches during
subsequent processing of the corresponding round.

Temporary API failures and repeated workflow executions have
been verified in the isolated test environment.

## Approval Recovery

Expired or manually terminated approval executions can be
recovered through the dedicated API endpoint:

`POST /retention/round-cases/{case_id}/recover-approval`

Recovery requires the expected approval execution ID and an
explicit recovery reason.

The backend revokes the previous approval registration before
allowing a replacement execution to be registered.

Previously revoked executions cannot register again or submit
decisions for the recovered case.

### Expired Approvals

Approval links have a configurable validity period.

When no valid decision is received before expiration, the
approval workflow terminates without recording an approval
or rejection and without creating an email job.

The case remains pending until it is explicitly recovered.

### Manually Terminated Executions

Recovery of manually terminated executions requires operator
verification that the original n8n execution is no longer active.

The backend does not independently verify n8n execution
termination.

### Recovery Boundaries

Recovery is a controlled operation rather than unrestricted
automatic redispatch.

It must not overwrite completed cases or previously recorded
approval decisions.

After successful recovery, the corresponding evaluation round
can be executed again to initiate a replacement approval.

See [Approval Security](security.md#approval-security).

### Dashboard Behavior During Approval Recovery

The dashboard retrieves the current approval link for the
selected retention case.

If an approval execution has expired or been revoked, the
previous approval link is no longer returned by the API.

When a replacement execution is registered, the dashboard
checks whether its execution ID matches the currently displayed
case. If the identifiers differ, the user is prompted to
refresh the dashboard before opening the replacement form.

This prevents the dashboard from presenting a newly registered
approval link alongside outdated case information.

Approval recovery does not automatically approve or reject
a discount proposal.

## Email Processing

Email processing is separated into two persisted operations:

1. Create or retrieve the email job.
2. Simulate delivery and complete the associated retention case.

An existing email job is reused rather than recreated.

Repeated simulation requests do not create additional email jobs
or repeat completed simulated delivery.

Approved discount offers and eligible customer outreach cases
can resume incomplete email processing.

Rejected discount offers do not generate email jobs.

No real external communication provider is contacted.

## Verification

The reliability mechanisms are covered by automated tests and
practical integration scenarios, including:

- Repeated workflow execution.
- Temporary API unavailability.
- Invalid API credentials.
- Container restarts and persistent state.
- Interrupted approval processing.
- Expired and revoked approval executions.
- Approval and rejection decisions.
- Fresh installation and credential provisioning.

The acceptance CLI also supports state comparison using
record counts and SHA-256 fingerprints.

See [Testing and Acceptance](testing.md).

These checks verify the local automation lifecycle and simulated
email processing.

They do not establish exactly-once delivery guarantees for
external communication providers.

## Demo Scope

The project demonstrates workflow orchestration, state management,
approval handling, and customer lifecycle tracking.

Its design intentionally avoids dependencies on external
production systems.

| Component | Demo implementation |
|---|---|
| Customer records | 300 fictional customers |
| Churn-risk scores | Synthetic probabilities |
| Customer cancellations | Deterministic simulation |
| Retention policies | Predefined decision rules |
| Customer communication | Simulated email delivery |
| Approval decisions | Manual or reproducibly simulated decisions |

The simulation does not establish the predictive accuracy of
a trained churn model or measure the causal impact of retention
interventions.

## Production Considerations

The application demonstrates a production-oriented automation
architecture in a reproducible local environment.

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
implementations without requiring the demonstration to depend
on external production systems.

The appropriate implementation depends on the target environment,
organizational requirements, and existing infrastructure.
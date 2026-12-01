"""Validate the exported n8n workflows and their references."""

import json
from pathlib import Path

import pytest

WORKFLOW_DIRECTORY = Path(__file__).resolve().parents[1] / "n8n" / "workflows"


def load_workflow(filename: str) -> dict:
    """Read one exported n8n workflow."""
    path = WORKFLOW_DIRECTORY / filename
    return json.loads(path.read_text(encoding="utf-8"))


def test_workflow_names_and_ids() -> None:
    main = load_workflow("customer-retention-automation.json")
    approval = load_workflow("retention-approval.json")

    assert main["name"] == "Customer Retention Automation"
    assert approval["name"] == "Retention Approval"

    assert main["id"]
    assert approval["id"]
    assert main["id"] != approval["id"]


def test_subworkflow_references() -> None:
    main = load_workflow("customer-retention-automation.json")
    approval = load_workflow("retention-approval.json")

    nodes = [
        node
        for node in main["nodes"]
        if node["type"] == "n8n-nodes-base.executeWorkflow"
    ]

    assert len(nodes) == 1

    reference = nodes[0]["parameters"]["workflowId"]

    assert reference["value"] == approval["id"]


def test_workflow_node_ids_are_unique() -> None:
    for filename in (
        "customer-retention-automation.json",
        "retention-approval.json",
    ):
        workflow = load_workflow(filename)
        node_ids = [node["id"] for node in workflow["nodes"]]

        assert len(node_ids) == len(set(node_ids))


def test_no_deactivated_retry_nodes() -> None:
    main = load_workflow("customer-retention-automation.json")

    forbidden_names = {
        "Retry Failed Dispatch",
        "Retry Allowed?",
        "Start Retention Approval1",
    }

    actual_names = {node["name"] for node in main["nodes"]}

    assert not forbidden_names.intersection(actual_names)


@pytest.fixture
def recovery_workflow():
    """Load the main retention workflow for recovery checks."""
    path = (
        Path(__file__).resolve().parents[1]
        / "n8n"
        / "workflows"
        / "customer-retention-automation.json"
    )

    return json.loads(path.read_text(encoding="utf-8"))


def get_output_targets(workflow, node_name):
    """Return connected target names for each node output."""
    outputs = workflow["connections"][node_name]["main"]

    return [[connection["node"] for connection in output] for output in outputs]


def get_recovery_node(workflow, node_name):
    """Return a workflow node by its unique name."""
    return next(node for node in workflow["nodes"] if node["name"] == node_name)


def test_discount_recovery_switch_connections(recovery_workflow):
    node = get_recovery_node(
        recovery_workflow,
        "Route Discount Case",
    )

    rules = node["parameters"]["rules"]["values"]

    assert [rule["outputKey"] for rule in rules] == [
        "Start Approval",
        "Recover Dispatch",
        "Resume Email",
        "Skip Case",
    ]

    assert node["parameters"]["options"]["fallbackOutput"] == "extra"

    assert get_output_targets(
        recovery_workflow,
        "Route Discount Case",
    ) == [
        ["Start Retention Approval"],
        ["Recover Failed Dispatch"],
        ["Resume Discount Email Job"],
        ["Skip Discount Case"],
        ["Invalid Discount Response"],
    ]


def test_outreach_recovery_switch_connections(recovery_workflow):
    node = get_recovery_node(
        recovery_workflow,
        "Route Outreach Case",
    )

    rules = node["parameters"]["rules"]["values"]

    assert [rule["outputKey"] for rule in rules] == [
        "Process Email",
        "Skip Completed",
    ]

    assert node["parameters"]["options"]["fallbackOutput"] == "extra"

    assert get_output_targets(
        recovery_workflow,
        "Route Outreach Case",
    ) == [
        ["Create Contact Email"],
        ["Skip Completed Outreach"],
        ["Invalid Outreach Response"],
    ]


def test_no_action_switch_accepts_successful_responses(
    recovery_workflow,
):
    node = get_recovery_node(
        recovery_workflow,
        "No Action Recorded?",
    )

    rules = node["parameters"]["rules"]["values"]

    assert len(rules) == 1
    assert rules[0]["outputKey"] == "Completed"

    expression = rules[0]["conditions"]["conditions"][0]["leftValue"]

    assert "[200, 201]" in expression
    assert "'completed'" in expression

    assert node["parameters"]["options"]["fallbackOutput"] == "extra"

    assert get_output_targets(
        recovery_workflow,
        "No Action Recorded?",
    ) == [
        [],
        ["Invalid No Action Response"],
    ]


def test_failed_dispatch_recovery_path(recovery_workflow):
    node = get_recovery_node(
        recovery_workflow,
        "Recover Failed Dispatch",
    )

    assert node["type"] == "n8n-nodes-base.httpRequest"
    assert node["parameters"]["method"] == "POST"
    assert "/recover-dispatch" in node["parameters"]["url"]

    assert get_output_targets(
        recovery_workflow,
        "Recover Failed Dispatch",
    ) == [
        ["Start Retention Approval"],
    ]


def test_discount_email_resumption_path(recovery_workflow):
    job_node = get_recovery_node(
        recovery_workflow,
        "Resume Discount Email Job",
    )

    simulation_node = get_recovery_node(
        recovery_workflow,
        "Resume Discount Email Simulation",
    )

    assert job_node["parameters"]["method"] == "POST"
    assert "/email-job" in job_node["parameters"]["url"]

    assert simulation_node["parameters"]["method"] == "POST"
    assert "/simulate-email" in simulation_node["parameters"]["url"]

    assert get_output_targets(
        recovery_workflow,
        "Resume Discount Email Job",
    ) == [
        ["Resume Discount Email Simulation"],
    ]

    assert get_output_targets(
        recovery_workflow,
        "Resume Discount Email Simulation",
    ) == [
        ["Loop Discount Cases"],
    ]


def test_recovery_workflow_has_unique_node_names(
    recovery_workflow,
):
    names = [node["name"] for node in recovery_workflow["nodes"]]

    assert len(names) == len(set(names))


def test_recovery_workflow_connections_reference_existing_nodes(
    recovery_workflow,
):
    names = {node["name"] for node in recovery_workflow["nodes"]}

    for source, connections in recovery_workflow["connections"].items():
        assert source in names

        for outputs in connections.values():
            for output in outputs:
                for connection in output:
                    assert connection["node"] in names


@pytest.mark.parametrize(
    "filename",
    [
        "customer-retention-automation.json",
        "retention-approval.json",
    ],
)
def test_http_nodes_have_explicit_timeouts(filename):
    path = Path(__file__).resolve().parents[1] / "n8n" / "workflows" / filename

    workflow = json.loads(path.read_text(encoding="utf-8"))

    http_nodes = [
        node
        for node in workflow["nodes"]
        if node["type"] == "n8n-nodes-base.httpRequest"
    ]

    assert http_nodes

    for node in http_nodes:
        assert node["parameters"]["options"]["timeout"] == 15_000, node["name"]


@pytest.mark.parametrize(
    "filename",
    [
        "customer-retention-automation.json",
        "retention-approval.json",
    ],
)
def test_http_nodes_have_controlled_retry_policy(filename):
    path = Path(__file__).resolve().parents[1] / "n8n" / "workflows" / filename

    workflow = json.loads(path.read_text(encoding="utf-8"))

    http_nodes = [
        node
        for node in workflow["nodes"]
        if node["type"] == "n8n-nodes-base.httpRequest"
    ]

    assert http_nodes

    for node in http_nodes:
        if node["name"] == "Mark Dispatch Failed":
            assert node["retryOnFail"] is False
            continue

        assert node["retryOnFail"] is True, node["name"]
        assert node["maxTries"] == 3, node["name"]
        assert node["waitBetweenTries"] == 2_000, node["name"]


@pytest.mark.parametrize(
    "filename",
    [
        "customer-retention-automation.json",
        "retention-approval.json",
    ],
)
def test_http_nodes_stop_on_unhandled_errors(filename):
    path = Path(__file__).resolve().parents[1] / "n8n" / "workflows" / filename

    workflow = json.loads(path.read_text(encoding="utf-8"))

    for node in workflow["nodes"]:
        if node["type"] != "n8n-nodes-base.httpRequest":
            continue

        assert node["onError"] == "stopWorkflow", node["name"]
        assert not node.get("continueOnFail", False), node["name"]


def test_approval_subworkflow_has_no_automatic_retry(
    recovery_workflow,
):
    node = get_recovery_node(
        recovery_workflow,
        "Start Retention Approval",
    )

    assert node.get("retryOnFail", False) is False
    assert node["onError"] == "continueErrorOutput"

    assert node["parameters"]["options"]["waitForSubWorkflow"] is False


def test_approval_form_requires_explicit_decision():
    path = (
        Path(__file__).resolve().parents[1]
        / "n8n"
        / "workflows"
        / "retention-approval.json"
    )

    workflow = json.loads(path.read_text(encoding="utf-8"))

    node = next(
        node for node in workflow["nodes"] if node["name"] == "Wait for Approval"
    )

    fields = node["parameters"]["formFields"]["values"]

    decision = next(field for field in fields if field["fieldLabel"] == "decision")

    assert decision["requiredField"] is True
    assert not decision.get("defaultValue")

    assert [option["option"] for option in decision["fieldOptions"]["values"]] == [
        "approved",
        "rejected",
    ]


def test_approval_wait_uses_backend_expiration():
    workflow = load_workflow("retention-approval.json")
    wait = get_recovery_node(workflow, "Wait for Approval")

    parameters = wait["parameters"]

    assert parameters["limitWaitTime"] is True
    assert parameters["limitType"] == "atSpecifiedTime"

    expression = parameters["maxDateAndTime"]

    assert "$json.approval_expires_at" in expression
    assert ".replace(' ', 'T')" in expression
    assert "+ 'Z'" in expression

    assert "Approval expires (UTC)" in parameters["formDescription"]


def test_approval_wait_requires_valid_decision_before_processing():
    workflow = load_workflow("retention-approval.json")

    assert get_output_targets(workflow, "Wait for Approval") == [
        ["Valid Decision Received?"],
    ]

    guard = get_recovery_node(
        workflow,
        "Valid Decision Received?",
    )

    condition = guard["parameters"]["conditions"]["conditions"][0]

    assert condition["leftValue"] == (
        "={{ ['approved', 'rejected'].includes($json.decision) }}"
    )

    assert get_output_targets(
        workflow,
        "Valid Decision Received?",
    ) == [
        ["Discount Approved?"],
        ["No Valid Decision"],
    ]


def test_missing_approval_decision_has_no_business_side_effects():
    workflow = load_workflow("retention-approval.json")

    node = get_recovery_node(
        workflow,
        "No Valid Decision",
    )

    assert node["type"] == "n8n-nodes-base.set"

    assert (
        not workflow["connections"]
        .get(
            "No Valid Decision",
            {},
        )
        .get("main")
    )

    assert get_output_targets(workflow, "Discount Approved?") == [
        ["Save Approval"],
        ["Save Rejection"],
    ]


def test_retention_workflow_has_central_configuration():
    workflow = load_workflow("customer-retention-automation.json")

    node = get_recovery_node(
        workflow,
        "Simulation Config",
    )

    assignments = node["parameters"]["assignments"]["assignments"]

    config = {item["name"]: (item["type"], item["value"]) for item in assignments}

    assert config == {
        "round_id": ("string", "day-000"),
        "proposed_discount_percent": ("number", 10),
    }


def test_customer_request_has_no_unused_query_parameters():
    workflow = load_workflow("customer-retention-automation.json")

    node = get_recovery_node(
        workflow,
        "Fetch Evaluated Customers",
    )

    parameters = node["parameters"]

    assert not parameters.get("sendQuery", False)
    assert "queryParameters" not in parameters


def test_discount_proposal_uses_central_configuration():
    workflow = load_workflow("customer-retention-automation.json")

    node = get_recovery_node(
        workflow,
        "Discount Proposal",
    )

    expression = node["parameters"]["jsonOutput"]

    assert expression.startswith("={{")
    assert not expression.startswith("=={{")

    assert "$('Simulation Config').first().json.proposed_discount_percent" in expression

    assert "proposed_discount_percent: 10" not in expression


def test_configuration_validated_before_customer_request():
    workflow = load_workflow("customer-retention-automation.json")

    node = get_recovery_node(
        workflow,
        "Validate Configuration",
    )

    assert node["type"] == "n8n-nodes-base.code"

    assert get_output_targets(
        workflow,
        "Simulation Config",
    ) == [
        ["Validate Configuration"],
    ]

    assert get_output_targets(
        workflow,
        "Validate Configuration",
    ) == [
        ["Fetch Evaluated Customers"],
    ]

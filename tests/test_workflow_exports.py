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
        "case created?",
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
        "case created?",
    ) == [
        ["Start Retention Approval"],
        ["Recover Failed Dispatch"],
        ["Resume Discount Email Job"],
        ["Duplicate Case log"],
        ["Stop and Error"],
    ]


def test_outreach_recovery_switch_connections(recovery_workflow):
    node = get_recovery_node(
        recovery_workflow,
        "Outreach Case Created?",
    )

    rules = node["parameters"]["rules"]["values"]

    assert [rule["outputKey"] for rule in rules] == [
        "Process Email",
        "Skip Completed",
    ]

    assert node["parameters"]["options"]["fallbackOutput"] == "extra"

    assert get_output_targets(
        recovery_workflow,
        "Outreach Case Created?",
    ) == [
        ["Create Contact Email"],
        ["Outreach Duplicate Log"],
        ["Stop and Error2"],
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
        ["Stop and Error3"],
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
        ["Loop Over Items"],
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

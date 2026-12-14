"""Tests for the modular retention dashboard."""

import json
from io import BytesIO
from unittest.mock import MagicMock, patch

import pytest

from customer_retention_automation.dashboard import api_client, cases
from customer_retention_automation.dashboard.data_processing import (
    customer_case_history,
    prepare_approval_rows,
    prepare_case_rows,
    summarize_all_rounds,
    summarize_round_cases,
    summarize_total,
)


@pytest.fixture
def sample_cases() -> list[dict]:
    """Return representative cases from three simulation rounds."""
    return [
        {
            "case_id": "day-000:synthetic-0001",
            "round_id": "day-000",
            "customer_id": "synthetic-0001",
            "action": "offer_discount",
            "status": "completed",
            "churn_probability": 0.92,
            "proposed_discount_percent": 10.0,
            "approval_execution_id": "201",
            "created_at": "2026-11-23 10:00:00",
            "updated_at": "2026-11-23 10:05:00",
        },
        {
            "case_id": "day-000:synthetic-0002",
            "round_id": "day-000",
            "customer_id": "synthetic-0002",
            "action": "offer_discount",
            "status": "rejected",
            "churn_probability": 0.85,
            "proposed_discount_percent": 10.0,
            "approval_execution_id": "202",
            "created_at": "2026-11-23 10:00:00",
            "updated_at": "2026-11-23 10:06:00",
        },
        {
            "case_id": "day-000:synthetic-0003",
            "round_id": "day-000",
            "customer_id": "synthetic-0003",
            "action": "send_email",
            "status": "completed",
            "churn_probability": 0.75,
            "proposed_discount_percent": None,
            "created_at": "2026-11-23 10:00:00",
            "updated_at": "2026-11-23 10:01:00",
        },
        {
            "case_id": "day-030:synthetic-0001",
            "round_id": "day-030",
            "customer_id": "synthetic-0001",
            "action": "no_action",
            "status": "completed",
            "churn_probability": 0.30,
            "proposed_discount_percent": None,
            "created_at": "2026-11-24 10:00:00",
            "updated_at": "2026-11-24 10:00:00",
        },
        {
            "case_id": "day-060:synthetic-0001",
            "round_id": "day-060",
            "customer_id": "synthetic-0001",
            "action": "offer_discount",
            "status": "pending",
            "churn_probability": 0.88,
            "proposed_discount_percent": 10.0,
            "approval_execution_id": "301",
            "created_at": "2026-11-24 11:00:00",
            "updated_at": "2026-11-24 11:00:00",
        },
    ]


def test_round_summary_counts_actions_and_statuses(
    sample_cases: list[dict],
) -> None:
    summary = summarize_round_cases(sample_cases)

    assert summary["total"] == 5
    assert summary["no_action"] == 1
    assert summary["send_email"] == 1
    assert summary["offer_discount"] == 3

    assert summary["completed"] == 3
    assert summary["rejected"] == 1
    assert summary["pending"] == 1
    assert summary["dispatch_failed"] == 0


def test_discount_approval_rate_excludes_pending_cases(
    sample_cases: list[dict],
) -> None:
    summary = summarize_total(sample_cases)

    assert summary["approved_discounts"] == 1
    assert summary["rejected_discounts"] == 1
    assert summary["pending_discounts"] == 1
    assert summary["approval_rate"] == pytest.approx(0.5)


def test_empty_case_summary() -> None:
    summary = summarize_round_cases([])

    assert summary["total"] == 0
    assert summary["approved_discounts"] == 0
    assert summary["rejected_discounts"] == 0
    assert summary["approval_rate"] == 0.0


def test_summarize_all_rounds(
    sample_cases: list[dict],
) -> None:
    summaries = summarize_all_rounds(sample_cases)

    assert len(summaries) == 3
    assert [row["round_id"] for row in summaries] == [
        "day-000",
        "day-030",
        "day-060",
    ]
    assert [row["simulation_day"] for row in summaries] == [
        0,
        30,
        60,
    ]
    assert [row["total"] for row in summaries] == [
        3,
        1,
        1,
    ]


def test_prepare_case_rows_converts_risk_to_percent(
    sample_cases: list[dict],
) -> None:
    rows = prepare_case_rows(sample_cases)

    assert len(rows) == 5

    first = rows[0]
    assert first["Round"] == "day-000"
    assert first["Customer"] == "synthetic-0001"
    assert first["Churn risk (%)"] == pytest.approx(92.0)
    assert first["Discount (%)"] == 10.0


def test_prepare_approval_rows_only_includes_discounts(
    sample_cases: list[dict],
) -> None:
    rows = prepare_approval_rows(sample_cases)

    assert len(rows) == 3
    assert [row["Decision"] for row in rows] == [
        "Approved",
        "Rejected",
        "Pending",
    ]


def test_customer_history_is_ordered_by_round(
    sample_cases: list[dict],
) -> None:
    shuffled = list(reversed(sample_cases))

    history = customer_case_history(
        shuffled,
        "synthetic-0001",
    )

    assert [case["round_id"] for case in history] == [
        "day-000",
        "day-030",
        "day-060",
    ]


def test_customer_history_unknown_customer(
    sample_cases: list[dict],
) -> None:
    assert (
        customer_case_history(
            sample_cases,
            "synthetic-9999",
        )
        == []
    )


@pytest.mark.parametrize(
    "round_id",
    ["day-000", "day-030", "day-060"],
)
def test_fetch_round_cases_uses_correct_filter(
    monkeypatch: pytest.MonkeyPatch,
    round_id: str,
) -> None:
    captured = {}

    def fake_get_json(
        path: str,
        params: dict[str, str] | None = None,
    ) -> dict:
        captured["path"] = path
        captured["params"] = params
        return {"cases": [{"round_id": round_id}]}

    monkeypatch.setattr(
        api_client,
        "get_json",
        fake_get_json,
    )

    cases = api_client.fetch_round_cases(round_id)

    assert captured["path"] == "/retention/round-cases"
    assert captured["params"] == {"round_id": round_id}
    assert cases == [{"round_id": round_id}]


def test_fetch_round_cases_rejects_unknown_round() -> None:
    with pytest.raises(ValueError, match="Unknown simulation round"):
        api_client.fetch_round_cases("day-999")


def test_fetch_all_round_cases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requested = []

    def fake_fetch_round_cases(round_id: str) -> list[dict]:
        requested.append(round_id)
        return [{"round_id": round_id}]

    monkeypatch.setattr(
        api_client,
        "fetch_round_cases",
        fake_fetch_round_cases,
    )

    cases = api_client.fetch_all_round_cases()

    assert requested == [
        "day-000",
        "day-030",
        "day-060",
    ]
    assert len(cases) == 3


def test_fetch_round_email_jobs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_get_json(
        path: str,
        params: dict[str, str] | None = None,
    ) -> dict:
        assert path == "/retention/round-email-jobs"
        assert params is None
        return {"jobs": [{"status": "simulated"}]}

    monkeypatch.setattr(
        api_client,
        "get_json",
        fake_get_json,
    )

    assert api_client.fetch_round_email_jobs() == [{"status": "simulated"}]


def test_fetch_churn_customer_encodes_customer_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requested = []

    def fake_get_json(
        path: str,
        params: dict[str, str] | None = None,
    ) -> dict:
        requested.append(path)
        return {"customer_id": "synthetic/0001"}

    monkeypatch.setattr(
        api_client,
        "get_json",
        fake_get_json,
    )

    customer = api_client.fetch_churn_customer("synthetic/0001")

    assert requested == ["/retention/churn-simulation/customers/synthetic%2F0001"]
    assert customer["customer_id"] == "synthetic/0001"


def test_get_json_uses_configured_api_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "RETENTION_API_URL",
        "http://localhost:9999/",
    )
    monkeypatch.setenv("RETENTION_API_KEY", "test-secret")

    payload = {"cases": [{"case_id": "test-case"}]}

    with patch.object(
        api_client,
        "urlopen",
        return_value=BytesIO(json.dumps(payload).encode()),
    ) as mocked_urlopen:
        result = api_client.get_json(
            "/retention/round-cases",
            {"round_id": "day-000"},
        )

    assert result == payload

    mocked_urlopen.assert_called_once()

    request = mocked_urlopen.call_args.args[0]

    assert request.full_url == (
        "http://localhost:9999/retention/round-cases?round_id=day-000"
    )
    assert request.get_method() == "GET"
    assert request.get_header("X-api-key") == "test-secret"
    assert request.get_header("Accept") == "application/json"
    assert mocked_urlopen.call_args.kwargs == {"timeout": 15}


def test_get_json_wraps_connection_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failing_urlopen(url: str, timeout: int) -> None:
        raise OSError("Connection refused")

    monkeypatch.setattr(
        api_client,
        "urlopen",
        failing_urlopen,
    )

    with pytest.raises(
        api_client.RetentionAPIError,
        match="Connection refused",
    ):
        api_client.get_json("/retention/round-cases")


def test_api_headers_include_configured_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RETENTION_API_KEY", "test-secret")

    assert api_client.api_headers() == {
        "Accept": "application/json",
        "X-API-Key": "test-secret",
    }


def test_api_headers_allow_local_demo_without_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("RETENTION_API_KEY", raising=False)

    assert api_client.api_headers() == {
        "Accept": "application/json",
    }


@pytest.fixture
def approval_payload() -> dict:
    """Return a representative active approval response."""
    return {
        "available": True,
        "case_id": "day-000:synthetic-0007",
        "approval_url": ("http://localhost:5679/form-waiting/123?signature=abc123"),
        "approval_execution_id": "123",
        "approval_expires_at": "2099-12-31 23:59:59",
    }


def test_fetch_round_approval_link(approval_payload):
    with patch.object(
        api_client,
        "get_json",
        return_value=approval_payload,
    ) as get_json:
        result = api_client.fetch_round_approval_link("day-000:synthetic-0007")

    assert result == approval_payload

    get_json.assert_called_once_with(
        "/retention/round-cases/day-000%3Asynthetic-0007/approval-link"
    )


def test_fetch_unavailable_round_approval_link():
    with patch.object(
        api_client,
        "get_json",
        return_value={"available": False},
    ):
        result = api_client.fetch_round_approval_link("day-000:synthetic-0007")

    assert result is None


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        "invalid",
        {},
        {"available": "true"},
        {"available": 1},
    ],
)
def test_invalid_approval_response_raises_error(payload):
    with (
        patch.object(
            api_client,
            "get_json",
            return_value=payload,
        ),
        pytest.raises(api_client.RetentionAPIError),
    ):
        api_client.fetch_round_approval_link("day-000:synthetic-0007")


@pytest.mark.parametrize(
    "field",
    [
        "case_id",
        "approval_url",
        "approval_execution_id",
        "approval_expires_at",
    ],
)
def test_missing_approval_field_raises_error(
    approval_payload,
    field,
):
    approval_payload.pop(field)

    with (
        patch.object(
            api_client,
            "get_json",
            return_value=approval_payload,
        ),
        pytest.raises(api_client.RetentionAPIError),
    ):
        api_client.fetch_round_approval_link("day-000:synthetic-0007")


def test_mismatched_approval_case_id_raises_error(approval_payload):
    approval_payload["case_id"] = "day-000:synthetic-9999"

    with (
        patch.object(
            api_client,
            "get_json",
            return_value=approval_payload,
        ),
        pytest.raises(
            api_client.RetentionAPIError,
            match="Approval case ID mismatch",
        ),
    ):
        api_client.fetch_round_approval_link("day-000:synthetic-0007")


def test_unexpected_approval_destination_raises_error(approval_payload):
    approval_payload["approval_url"] = (
        "https://example.com/form-waiting/123?signature=abc123"
    )

    with (
        patch.object(
            api_client,
            "get_json",
            return_value=approval_payload,
        ),
        pytest.raises(
            api_client.RetentionAPIError,
            match="Invalid approval form URL",
        ),
    ):
        api_client.fetch_round_approval_link("day-000:synthetic-0007")


def test_approval_api_error_is_propagated():
    with (
        patch.object(
            api_client,
            "get_json",
            side_effect=api_client.RetentionAPIError("API unavailable"),
        ),
        pytest.raises(
            api_client.RetentionAPIError,
            match="API unavailable",
        ),
    ):
        api_client.fetch_round_approval_link("day-000:synthetic-0007")


@pytest.fixture
def pending_discount_case() -> dict:
    """Return a pending discount case for dashboard rendering tests."""
    return {
        "case_id": "day-000:synthetic-0007",
        "round_id": "day-000",
        "customer_id": "synthetic-0007",
        "action": "offer_discount",
        "status": "pending",
        "churn_probability": 0.8922,
        "proposed_discount_percent": 10.0,
        "approval_execution_id": "123",
        "approval_expires_at": "2099-12-31 23:59:59",
        "created_at": "2026-11-23 10:00:00",
        "updated_at": "2026-11-23 10:01:00",
    }


@pytest.fixture
def mock_streamlit():
    """Provide an isolated Streamlit rendering mock."""
    with patch.object(cases, "st") as streamlit:
        streamlit.columns.side_effect = lambda spec: [
            MagicMock() for _ in range(spec if isinstance(spec, int) else len(spec))
        ]

        streamlit.text_input.return_value = ""

        streamlit.selectbox.side_effect = lambda label, options, **kwargs: options[0]

        yield streamlit


@pytest.mark.parametrize(
    ("action", "status"),
    [
        ("offer_discount", "approved"),
        ("offer_discount", "rejected"),
        ("offer_discount", "completed"),
        ("offer_discount", "dispatch_failed"),
        ("send_email", "pending"),
        ("no_action", "completed"),
    ],
)
def test_pending_approvals_hidden_for_ineligible_cases(
    mock_streamlit,
    pending_discount_case,
    action,
    status,
):
    pending_discount_case["action"] = action
    pending_discount_case["status"] = status

    with patch.object(cases, "fetch_round_approval_link") as fetch:
        cases.render_pending_approvals([pending_discount_case])

    fetch.assert_not_called()
    mock_streamlit.subheader.assert_not_called()
    mock_streamlit.selectbox.assert_not_called()
    mock_streamlit.link_button.assert_not_called()


def test_pending_approvals_hidden_for_empty_cases(mock_streamlit):
    with patch.object(cases, "fetch_round_approval_link") as fetch:
        cases.render_pending_approvals([])

    fetch.assert_not_called()
    mock_streamlit.link_button.assert_not_called()


def test_pending_approval_renders_valid_link_button(
    mock_streamlit,
    pending_discount_case,
    approval_payload,
):
    with patch.object(
        cases,
        "fetch_round_approval_link",
        return_value=approval_payload,
    ) as fetch:
        cases.render_pending_approvals([pending_discount_case])

    fetch.assert_called_once_with(pending_discount_case["case_id"])

    mock_streamlit.subheader.assert_called_once_with("Pending approvals")

    mock_streamlit.link_button.assert_called_once_with(
        "Open approval form",
        url=approval_payload["approval_url"],
        type="primary",
        icon=":material/open_in_new:",
    )

    mock_streamlit.metric.assert_any_call(
        "Customer",
        "synthetic-0007",
    )
    mock_streamlit.metric.assert_any_call(
        "Churn risk",
        "89.22%",
    )
    mock_streamlit.metric.assert_any_call(
        "Proposed discount",
        "10.0%",
    )

    mock_streamlit.error.assert_not_called()
    mock_streamlit.warning.assert_not_called()


def test_pending_approval_without_execution_shows_information(
    mock_streamlit,
    pending_discount_case,
):
    pending_discount_case["approval_execution_id"] = None

    with patch.object(cases, "fetch_round_approval_link") as fetch:
        cases.render_pending_approvals([pending_discount_case])

    fetch.assert_not_called()
    mock_streamlit.info.assert_called_once()
    mock_streamlit.link_button.assert_not_called()


def test_unavailable_approval_shows_warning(
    mock_streamlit,
    pending_discount_case,
):
    with patch.object(
        cases,
        "fetch_round_approval_link",
        return_value=None,
    ):
        cases.render_pending_approvals([pending_discount_case])

    mock_streamlit.warning.assert_called_once()
    mock_streamlit.link_button.assert_not_called()


def test_changed_approval_execution_hides_link(
    mock_streamlit,
    pending_discount_case,
    approval_payload,
):
    approval_payload["approval_execution_id"] = "999"

    with patch.object(
        cases,
        "fetch_round_approval_link",
        return_value=approval_payload,
    ):
        cases.render_pending_approvals([pending_discount_case])

    mock_streamlit.info.assert_called_once()
    mock_streamlit.link_button.assert_not_called()


def test_approval_api_failure_shows_error(
    mock_streamlit,
    pending_discount_case,
):
    with patch.object(
        cases,
        "fetch_round_approval_link",
        side_effect=api_client.RetentionAPIError("API unavailable"),
    ):
        cases.render_pending_approvals([pending_discount_case])

    mock_streamlit.error.assert_called_once()
    mock_streamlit.link_button.assert_not_called()


def test_only_selected_approval_is_retrieved(
    mock_streamlit,
    pending_discount_case,
    approval_payload,
):
    second_case = {
        **pending_discount_case,
        "case_id": "day-060:synthetic-0300",
        "round_id": "day-060",
        "customer_id": "synthetic-0300",
        "approval_execution_id": "456",
    }

    second_approval = {
        **approval_payload,
        "case_id": second_case["case_id"],
        "approval_execution_id": "456",
        "approval_url": ("http://localhost:5679/form-waiting/456?signature=second"),
    }

    mock_streamlit.selectbox.side_effect = None
    mock_streamlit.selectbox.return_value = second_case["case_id"]

    with patch.object(
        cases,
        "fetch_round_approval_link",
        return_value=second_approval,
    ) as fetch:
        cases.render_pending_approvals([pending_discount_case, second_case])

    fetch.assert_called_once_with(second_case["case_id"])

    mock_streamlit.link_button.assert_called_once()

    assert (
        mock_streamlit.link_button.call_args.kwargs["url"]
        == second_approval["approval_url"]
    )


def test_customer_filter_limits_pending_approvals(
    mock_streamlit,
    pending_discount_case,
    approval_payload,
):
    second_case = {
        **pending_discount_case,
        "case_id": "day-060:synthetic-0300",
        "round_id": "day-060",
        "customer_id": "synthetic-0300",
        "approval_execution_id": "456",
    }

    mock_streamlit.text_input.return_value = "synthetic-0007"

    with patch.object(
        cases,
        "fetch_round_approval_link",
        return_value=approval_payload,
    ) as fetch:
        cases.render_cases([second_case, pending_discount_case])

    fetch.assert_called_once_with(pending_discount_case["case_id"])

    approval_selectbox = next(
        call
        for call in mock_streamlit.selectbox.call_args_list
        if call.kwargs.get("key") == "cases_pending_approval"
    )

    assert approval_selectbox.kwargs["options"] == [pending_discount_case["case_id"]]


def test_case_csv_export_excludes_approval_url(
    mock_streamlit,
    pending_discount_case,
    approval_payload,
):
    pending_discount_case["approval_url"] = approval_payload["approval_url"]

    with patch.object(
        cases,
        "fetch_round_approval_link",
        return_value=approval_payload,
    ):
        cases.render_cases([pending_discount_case])

    mock_streamlit.download_button.assert_called_once()
    mock_streamlit.link_button.assert_called_once()

    csv_data = mock_streamlit.download_button.call_args.kwargs["data"]
    csv_text = csv_data.decode("utf-8")

    assert "synthetic-0007" in csv_text
    assert "approval_url" not in csv_text
    assert "signature=" not in csv_text
    assert approval_payload["approval_url"] not in csv_text

    frame = mock_streamlit.dataframe.call_args.args[0]

    assert "approval_url" not in frame.columns
    assert approval_payload["approval_url"] not in frame.to_csv(index=False)

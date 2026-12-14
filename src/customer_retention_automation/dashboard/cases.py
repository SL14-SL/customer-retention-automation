"""Searchable retention case history."""

import pandas as pd
import streamlit as st

from customer_retention_automation.dashboard.api_client import (
    RetentionAPIError,
    fetch_round_approval_link,
)
from customer_retention_automation.dashboard.data_processing import (
    prepare_case_rows,
)

ROUND_OPTIONS = ["All rounds", "day-000", "day-030", "day-060"]

ACTION_LABELS = {
    "no_action": "No action",
    "send_email": "Customer outreach",
    "offer_discount": "Discount offer",
}

STATUS_LABELS = {
    "pending": "Pending",
    "approved": "Approved",
    "rejected": "Rejected",
    "completed": "Completed",
    "dispatch_failed": "Dispatch failed",
}


def render_pending_approvals(cases: list[dict]) -> None:
    """Render the approval form for a selected pending discount case."""
    pending_cases = {
        case["case_id"]: case
        for case in cases
        if case["action"] == "offer_discount" and case["status"] == "pending"
    }

    if not pending_cases:
        return

    st.divider()

    st.subheader("Pending approvals")
    st.caption(
        "Review proposed discount offers and open the corresponding "
        "approval form to approve or reject an offer."
    )

    selected_case_id = st.selectbox(
        "Select discount offer",
        options=list(pending_cases),
        format_func=lambda case_id: (
            f"{pending_cases[case_id]['round_id']} · "
            f"{pending_cases[case_id]['customer_id']}"
        ),
        key="cases_pending_approval",
    )

    if selected_case_id is None:
        return

    selected_case = pending_cases[selected_case_id]

    with st.container(border=True):
        customer_col, risk_col, discount_col = st.columns(3)

        with customer_col:
            st.metric(
                "Customer",
                selected_case["customer_id"],
            )

        with risk_col:
            st.metric(
                "Churn risk",
                f"{selected_case['churn_probability']:.2%}",
            )

        with discount_col:
            discount = selected_case.get("proposed_discount_percent")

            st.metric(
                "Proposed discount",
                f"{discount:.1f}%" if discount is not None else "—",
            )

        if not selected_case.get("approval_execution_id"):
            st.info(
                "The approval form is being prepared. "
                "Refresh the dashboard to check again."
            )
            return

        try:
            approval = fetch_round_approval_link(selected_case_id)
        except RetentionAPIError:
            st.error("The approval form could not be retrieved. Please try again.")
            return

        if approval is None:
            st.warning(
                "The approval form has expired or is no longer available. "
                "Refresh the dashboard to check the latest case status."
            )
            return

        if approval["approval_execution_id"] != selected_case["approval_execution_id"]:
            st.info(
                "The approval request has changed. "
                "Refresh the dashboard to load the latest offer."
            )
            return

        st.caption(f"Approval expires at {approval['approval_expires_at']} UTC")

        st.link_button(
            "Open approval form",
            url=approval["approval_url"],
            type="primary",
            icon=":material/open_in_new:",
        )

        st.caption(
            "The approval form opens in a new tab. "
            "Refresh the dashboard after submitting your decision."
        )

    st.divider()


def render_cases(cases: list[dict]) -> None:
    """Render the round-specific retention case history."""
    st.subheader("Retention Cases")
    st.caption(
        "Browse customer actions across all three simulation rounds. "
        "A customer can have one case in each round."
    )

    search_col, round_col = st.columns([2, 1])

    with search_col:
        search = st.text_input(
            "Customer ID",
            placeholder="Search synthetic customers...",
            key="cases_customer_search",
        )

    with round_col:
        selected_round = st.selectbox(
            "Simulation round",
            ROUND_OPTIONS,
            key="cases_round",
        )

    action_col, status_col = st.columns(2)

    with action_col:
        selected_action = st.selectbox(
            "Action",
            ["All actions", *ACTION_LABELS.values()],
            key="cases_action",
        )

    with status_col:
        selected_status = st.selectbox(
            "Status",
            ["All statuses", *STATUS_LABELS.values()],
            key="cases_status",
        )

    visible_cases = [
        case
        for case in cases
        if search.lower() in case["customer_id"].lower()
        and (selected_round == "All rounds" or case["round_id"] == selected_round)
        and (
            selected_action == "All actions"
            or ACTION_LABELS.get(case["action"]) == selected_action
        )
        and (
            selected_status == "All statuses"
            or STATUS_LABELS.get(case["status"]) == selected_status
        )
    ]

    total_col, completed_col, pending_col = st.columns(3)

    with total_col:
        st.metric("Matching cases", len(visible_cases))

    with completed_col:
        st.metric(
            "Completed",
            sum(case["status"] == "completed" for case in visible_cases),
        )

    with pending_col:
        st.metric(
            "Pending",
            sum(case["status"] == "pending" for case in visible_cases),
        )

    render_pending_approvals(visible_cases)

    st.caption(f"Showing {len(visible_cases)} of {len(cases)} cases")

    if not visible_cases:
        st.info("No cases match the selected filters.")
        return

    rows = prepare_case_rows(visible_cases)
    frame = pd.DataFrame(rows)

    frame["Action"] = frame["Action"].map(ACTION_LABELS)
    frame["Status"] = frame["Status"].map(STATUS_LABELS)

    frame = frame.sort_values(
        ["Round", "Customer"],
        ascending=[True, True],
        kind="stable",
    )

    st.dataframe(
        frame,
        hide_index=True,
        width="stretch",
        column_config={
            **{
                column: st.column_config.TextColumn(
                    column,
                    alignment="left",
                )
                for column in frame.columns
                if column not in {"Churn risk (%)", "Discount (%)"}
            },
            "Churn risk (%)": st.column_config.NumberColumn(
                "Churn risk (%)",
                format="%.2f%%",
                alignment="left",
            ),
            "Discount (%)": st.column_config.NumberColumn(
                "Discount (%)",
                format="%.1f%%",
                alignment="left",
            ),
        },
    )

    csv_data = frame.to_csv(index=False).encode("utf-8")

    st.download_button(
        "Export filtered cases as CSV",
        data=csv_data,
        file_name="retention_cases.csv",
        mime="text/csv",
        key="cases_download",
    )

    st.caption(
        "All customer records and risk scores are synthetic. "
        "Completed means the chosen workflow action was processed."
    )

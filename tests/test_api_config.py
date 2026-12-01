"""Tests for retention API configuration."""

import pytest

from customer_retention_automation.api.config import (
    DEFAULT_APPROVAL_TTL_SECONDS,
    approval_ttl_seconds,
)


def test_default_approval_ttl(monkeypatch):
    monkeypatch.delenv(
        "RETENTION_APPROVAL_TTL_SECONDS",
        raising=False,
    )

    assert DEFAULT_APPROVAL_TTL_SECONDS == 259_200
    assert approval_ttl_seconds() == 259_200


@pytest.mark.parametrize(
    ("configured", "expected"),
    [
        ("1", 1),
        ("30", 30),
        ("3600", 3600),
        ("259200", 259_200),
    ],
)
def test_configured_approval_ttl(
    monkeypatch,
    configured,
    expected,
):
    monkeypatch.setenv(
        "RETENTION_APPROVAL_TTL_SECONDS",
        configured,
    )

    assert approval_ttl_seconds() == expected


@pytest.mark.parametrize(
    "configured",
    [
        "0",
        "-1",
        "-3600",
    ],
)
def test_non_positive_approval_ttl_is_rejected(
    monkeypatch,
    configured,
):
    monkeypatch.setenv(
        "RETENTION_APPROVAL_TTL_SECONDS",
        configured,
    )

    with pytest.raises(ValueError, match="must be positive"):
        approval_ttl_seconds()


@pytest.mark.parametrize(
    "configured",
    [
        "",
        "invalid",
        "1.5",
        "72h",
    ],
)
def test_invalid_approval_ttl_is_rejected(
    monkeypatch,
    configured,
):
    monkeypatch.setenv(
        "RETENTION_APPROVAL_TTL_SECONDS",
        configured,
    )

    with pytest.raises(ValueError, match="must be an integer"):
        approval_ttl_seconds()

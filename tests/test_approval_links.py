"""Tests for local n8n approval URL validation."""

import pytest

from customer_retention_automation.retention.approval_links import (
    validate_form_url,
)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:5679/form-waiting/123?signature=abc123",
        "http://127.0.0.1:5679/form-waiting/123?signature=abc123",
        "http://localhost:5680/form-waiting/456?signature=abc123",
        "http://127.0.0.1:5680/form-waiting/456?signature=abc123",
        "http://localhost:5679/form-waiting/123?signature=abc%2B123",
        "http://localhost:5679/form-waiting/123?test=1&signature=abc",
    ],
)
def test_valid_approval_url(url: str) -> None:
    validate_form_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "",
        "invalid-url",
        "http://localhost",
        "http://localhost:5679",
        "http://localhost:5679/form-waiting/",
        "http://localhost:5679/form-waiting/?signature=abc",
        "http://localhost:5679/form-waiting/123",
        "http://localhost:5679/form-waiting/123?signature=",
        "http://localhost:5679/form-waiting/123?signature=%20",
        "http://localhost:5679/form-waiting/123?other_signature=abc",
        "http://localhost:5679/form-waiting/123?signature=a&signature=b",
        "http://localhost:5679/form/123?signature=abc",
        "http://localhost:5679/webhook/123?signature=abc",
        "http://localhost:5679/form-waiting/../test?signature=abc",
        "http://localhost:5679/form-waiting/123?signature=abc#fragment",
        "http://localhost:5678/form-waiting/123?signature=abc",
        "http://localhost:9999/form-waiting/123?signature=abc",
        "http://localhost:invalid/form-waiting/123?signature=abc",
        "http://example.com:5679/form-waiting/123?signature=abc",
        "https://localhost:5679/form-waiting/123?signature=abc",
        "ftp://localhost:5679/form-waiting/123?signature=abc",
        "http://user@localhost:5679/form-waiting/123?signature=abc",
        "http://localhost:5679/form-waiting/123?signature=abc\n",
    ],
)
def test_invalid_approval_url(url: str) -> None:
    with pytest.raises(ValueError):
        validate_form_url(url)

"""Generate a temporary n8n credential import payload."""

import json
import os
import sys

CREDENTIAL_ID = "1OoEC812MPns7ct1"
CREDENTIAL_NAME = "Retention API"
CREDENTIAL_TYPE = "httpHeaderAuth"

INVALID_API_KEYS = frozenset(
    {
        "your-generated-secret",
        "change-me",
        "changeme",
        "replace-me",
    }
)


def validate_api_key(api_key: str) -> None:
    """Reject missing or obviously invalid API keys."""
    if not api_key or not api_key.strip():
        raise ValueError("RETENTION_API_KEY must not be empty")

    if api_key != api_key.strip():
        raise ValueError(
            "RETENTION_API_KEY must not contain surrounding whitespace"
        )

    if api_key.lower() in INVALID_API_KEYS:
        raise ValueError(
            "RETENTION_API_KEY must not use a placeholder value"
        )


def build_credential(api_key: str) -> dict:
    """Build a Header Auth credential with the expected workflow ID."""
    validate_api_key(api_key)

    return {
        "id": CREDENTIAL_ID,
        "name": CREDENTIAL_NAME,
        "type": CREDENTIAL_TYPE,
        "data": {
            "name": "X-API-Key",
            "value": api_key,
        },
    }


def main() -> None:
    """Write the credential payload for the n8n CLI."""
    api_key = os.getenv("RETENTION_API_KEY", "")

    try:
        credential = build_credential(api_key)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from None

    print(json.dumps([credential]))


if __name__ == "__main__":
    main()
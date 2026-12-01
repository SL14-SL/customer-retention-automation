"""Configuration helpers for the retention API."""

import os
from pathlib import Path

DEFAULT_APPROVAL_TTL_SECONDS = 72 * 60 * 60


def churn_simulation_database() -> Path:
    """Return the SQLite database used for the retention simulation."""
    return Path(
        os.getenv(
            "CHURN_SIM_DATABASE",
            "data/retention_churn_sim.sqlite",
        )
    )


def approval_ttl_seconds() -> int:
    """Return the configured approval validity period in seconds."""
    raw_value = os.getenv(
        "RETENTION_APPROVAL_TTL_SECONDS",
        str(DEFAULT_APPROVAL_TTL_SECONDS),
    )

    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ValueError("RETENTION_APPROVAL_TTL_SECONDS must be an integer") from exc

    if value <= 0:
        raise ValueError("RETENTION_APPROVAL_TTL_SECONDS must be positive")

    return value

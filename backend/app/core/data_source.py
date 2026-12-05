"""Single source of truth for which telemetry source the backend is running on."""

from __future__ import annotations

import os


def current_data_source() -> str:
    """Return the configured DATA_SOURCE ('mock' by default, or 'aws')."""
    return (os.getenv("DATA_SOURCE") or "mock").strip().lower()


def is_live_data_source() -> bool:
    """True when the backend reads a real AWS account.

    In live mode the API must never substitute built-in sample data for real
    (possibly empty) results, because the UI would present it as the account's data.
    """
    return current_data_source() == "aws"

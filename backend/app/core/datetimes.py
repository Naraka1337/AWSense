"""UTC ``Z`` serialization for API datetimes.

SQLite strips timezone info from ``DateTime(timezone=True)`` columns, so the
API used to emit naive datetimes whose meaning depended on the reader. Every
datetime field in an API response is now serialized as UTC with a ``Z``
suffix; naive values are treated as UTC (that is how they were stored).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from pydantic import PlainSerializer


def serialize_utc_z(value: datetime) -> str:
    """Format a datetime as an ISO-8601 UTC string with a ``Z`` suffix."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# Use as a field type in response models: the attribute stays a datetime in
# Python and only the JSON representation gains the explicit UTC 'Z' suffix.
UtcDateTime = Annotated[
    datetime,
    PlainSerializer(serialize_utc_z, return_type=str, when_used="json"),
]

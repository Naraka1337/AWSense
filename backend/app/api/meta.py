"""Metadata endpoint: which data source is active, which AWS account, which regions."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.data_source import current_data_source, is_live_data_source
from app.core.database import get_db
from app.models.entities import CloudResource
from app.services.telemetry_provider import get_telemetry_provider

router = APIRouter(prefix="/api/v1", tags=["meta"])

# Account ID never changes for a given set of credentials, so look it up once.
# A failed lookup is not cached, so a later request can retry.
_ACCOUNT_ID_CACHE: dict[str, str] = {}


class MetaResponse(BaseModel):
    """Describes the data the dashboard is currently showing."""

    data_source: Literal["mock", "aws"]
    account_id: str | None = Field(
        default=None,
        description="12-digit AWS account ID of the credentials in use; null for sample data.",
    )
    regions: list[str] = Field(
        default_factory=list,
        description="Distinct regions of the resources currently stored.",
    )


def reset_account_cache() -> None:
    """Clear the cached account ID (used by tests)."""
    _ACCOUNT_ID_CACHE.clear()


def _resolve_account_id() -> str | None:
    if not is_live_data_source():
        return None
    cached = _ACCOUNT_ID_CACHE.get("account_id")
    if cached:
        return cached
    provider = get_telemetry_provider("aws")
    lookup = getattr(provider, "get_account_id", None)
    account_id = lookup() if callable(lookup) else None
    if account_id:
        _ACCOUNT_ID_CACHE["account_id"] = account_id
    return account_id


@router.get("/meta", response_model=MetaResponse)
def get_meta(db: Session = Depends(get_db)) -> MetaResponse:
    """Return the active data source, AWS account ID (live mode only) and regions."""
    regions: list[str] = []
    # Depends is not resolved when this function is called directly in tests.
    if isinstance(db, Session):
        regions = sorted({r for r in db.scalars(select(CloudResource.region)).all() if r})
    source = "aws" if current_data_source() == "aws" else "mock"
    return MetaResponse(data_source=source, account_id=_resolve_account_id(), regions=regions)

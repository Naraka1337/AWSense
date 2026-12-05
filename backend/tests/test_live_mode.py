"""Live-AWS mode must never show built-in sample data, and /meta must report the truth."""

from __future__ import annotations

import sys
from collections.abc import Generator
from pathlib import Path

import boto3
import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api import meta as meta_module  # noqa: E402
from app.api.recommendations import reset_recommendations_state  # noqa: E402
from app.core import database  # noqa: E402
from app.core.database import build_engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.entities import (  # noqa: E402
    BackupStatus,
    CloudResource,
    Recommendation,
    RecommendationCategory,
    RecommendationState,
    ResourceType,
)
from app.services.telemetry_provider import Boto3TelemetryProvider  # noqa: E402


class _NoCostProvider:
    """Stands in for the AWS provider so no test ever reaches the network."""

    def get_cost_usage(self, days: int = 30) -> list[dict]:
        return []


@pytest.fixture
def empty_db_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    """Client on an EMPTY database. The lifespan is deliberately not run (no seeding)."""
    engine = build_engine(f"sqlite:///{(tmp_path / 'live_mode.db').as_posix()}")
    database.create_tables(engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = factory()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr("app.api.overview.get_telemetry_provider", lambda *a, **k: _NoCostProvider())
    reset_recommendations_state()
    meta_module.reset_account_cache()
    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)  # no `with`: lifespan (and its seeding) is skipped
    client.session_factory = factory  # type: ignore[attr-defined]
    try:
        yield client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
        meta_module.reset_account_cache()
        reset_recommendations_state()
        engine.dispose()


def _add_resource(client: TestClient, region: str = "eu-west-1") -> None:
    with client.session_factory() as session:  # type: ignore[attr-defined]
        session.add(
            CloudResource(
                resource_id="i-real-1",
                name="real-instance",
                resource_type=ResourceType.EC2,
                region=region,
                status="running",
                utilization_pct=40.0,
                backup_status=BackupStatus.PROTECTED,
                monthly_cost_usd=0.0,
            )
        )
        session.commit()


# --- mock mode keeps its sample fallbacks (regression guard) -------------------------------


def test_mock_mode_still_falls_back_to_sample_data(
    empty_db_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DATA_SOURCE", raising=False)
    assert empty_db_client.get("/api/v1/alerts").json()["total"] > 0
    assert empty_db_client.get("/api/v1/recommendations").json()["total"] > 0
    assert empty_db_client.get("/api/v1/overview").json()["monthly_spend_usd"] > 0


# --- live mode shows only real data --------------------------------------------------------


def test_live_mode_empty_account_shows_no_sample_data(
    empty_db_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATA_SOURCE", "aws")
    alerts = empty_db_client.get("/api/v1/alerts").json()
    assert alerts == {"total": 0, "alerts": []}

    recs = empty_db_client.get("/api/v1/recommendations").json()
    assert recs["total"] == 0
    assert recs["total_estimated_monthly_savings_usd"] == 0

    overview = empty_db_client.get("/api/v1/overview").json()
    assert overview["monthly_spend_usd"] == 0
    assert overview["cost_usage_trend"] == []


def test_live_mode_lists_only_real_recommendations_and_rejects_sample_ids(
    empty_db_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATA_SOURCE", "aws")
    _add_resource(empty_db_client)
    with empty_db_client.session_factory() as session:  # type: ignore[attr-defined]
        session.add(
            Recommendation(
                recommendation_id="real_rec_1",
                resource_id="i-real-1",
                category=RecommendationCategory.COST,
                title="Real recommendation",
                action="Resize",
                rationale="Underused",
                estimated_monthly_savings_usd=12.0,
                confidence="high",
                state=RecommendationState.PENDING,
            )
        )
        session.commit()

    ids = [r["recommendation_id"] for r in empty_db_client.get("/api/v1/recommendations").json()["recommendations"]]
    assert ids == ["real_rec_1"]

    # A built-in sample recommendation id must not be actionable on a live account.
    resp = empty_db_client.post("/api/v1/recommendations/rec_0001/action", json={"action": "approved"})
    assert resp.status_code == 404


# --- /meta ---------------------------------------------------------------------------------


def test_meta_mock_mode_reports_sample_source_and_stored_regions(
    empty_db_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DATA_SOURCE", raising=False)
    _add_resource(empty_db_client, region="eu-west-1")
    assert empty_db_client.get("/api/v1/meta").json() == {
        "data_source": "mock",
        "account_id": None,
        "regions": ["eu-west-1"],
    }


def test_meta_live_mode_reports_real_account_and_caches_it(
    empty_db_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATA_SOURCE", "aws")
    calls: list[int] = []

    class _Provider:
        def get_account_id(self) -> str:
            calls.append(1)
            return "123456789012"

    monkeypatch.setattr(meta_module, "get_telemetry_provider", lambda *a, **k: _Provider())
    for _ in range(3):
        body = empty_db_client.get("/api/v1/meta").json()
        assert body["data_source"] == "aws"
        assert body["account_id"] == "123456789012"
    assert len(calls) == 1  # looked up once, then cached


def test_meta_live_mode_failed_lookup_is_null_and_retried(
    empty_db_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATA_SOURCE", "aws")
    calls: list[int] = []

    class _Provider:
        def get_account_id(self) -> None:
            calls.append(1)
            return None

    monkeypatch.setattr(meta_module, "get_telemetry_provider", lambda *a, **k: _Provider())
    assert empty_db_client.get("/api/v1/meta").json()["account_id"] is None
    assert empty_db_client.get("/api/v1/meta").json()["account_id"] is None
    assert len(calls) == 2  # failures are not cached


# --- provider.get_account_id ---------------------------------------------------------------


def _provider_with_stubbed_sts(monkeypatch: pytest.MonkeyPatch):
    session = boto3.Session(
        region_name="us-east-1", aws_access_key_id="x", aws_secret_access_key="y"
    )
    sts = session.client("sts")
    stubber = Stubber(sts)
    monkeypatch.setattr(session, "client", lambda *_a, **_k: sts)
    return Boto3TelemetryProvider(session=session), stubber


def test_provider_get_account_id_success(monkeypatch: pytest.MonkeyPatch) -> None:
    provider, stubber = _provider_with_stubbed_sts(monkeypatch)
    stubber.add_response(
        "get_caller_identity",
        {"UserId": "AIDAEXAMPLE", "Account": "123456789012", "Arn": "arn:aws:iam::123456789012:user/awsense"},
    )
    with stubber:
        assert provider.get_account_id() == "123456789012"


def test_provider_get_account_id_returns_none_on_aws_error(monkeypatch: pytest.MonkeyPatch) -> None:
    provider, stubber = _provider_with_stubbed_sts(monkeypatch)
    stubber.add_client_error("get_caller_identity", service_error_code="ExpiredToken")
    with stubber:
        assert provider.get_account_id() is None

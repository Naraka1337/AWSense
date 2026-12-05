"""All API datetime fields serialize as UTC with a 'Z' suffix (task C).

SQLite returns naive datetimes; the API must not emit offset-less strings
whose meaning depends on the reader's timezone.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api.alerts import AlertItem  # noqa: E402
from app.api.resources import ResourceItem  # noqa: E402
from app.api.traffic import TrafficTimelinePoint  # noqa: E402
from app.core import database  # noqa: E402
from app.core.database import build_engine, get_db  # noqa: E402
from app.core.datetimes import serialize_utc_z  # noqa: E402
from app.main import app  # noqa: E402
from app.models.entities import AlertSeverity, AlertStatus  # noqa: E402
from app.services.correlator import SignalBreakdown  # noqa: E402


def test_serialize_utc_z_treats_naive_as_utc() -> None:
    assert serialize_utc_z(datetime(2026, 11, 21, 2, 50, 0)) == "2026-11-21T02:50:00Z"


def test_serialize_utc_z_converts_offsets_to_utc() -> None:
    plus_two = timezone(timedelta(hours=2))
    assert (
        serialize_utc_z(datetime(2026, 11, 21, 4, 50, 0, tzinfo=plus_two))
        == "2026-11-21T02:50:00Z"
    )


def test_alert_created_at_serializes_with_z() -> None:
    item = AlertItem(
        alert_id="a1",
        alert_type="iam",
        severity=AlertSeverity.HIGH,
        risk_score=50.0,
        title="t",
        signal_breakdown=SignalBreakdown(
            cloudtrail_count=0,
            metric_spike_count=0,
            cost_delta_count=0,
            iam_risk=0.0,
            resource_impact=0.0,
            cost_impact=0.0,
            traffic_anomaly=0.0,
            total_cost_delta_usd=0.0,
        ),
        summary="s",
        status=AlertStatus.OPEN,
        created_at=datetime(2026, 11, 21, 2, 50, 0),  # naive, as SQLite returns
    )
    payload = json.loads(item.model_dump_json())
    assert payload["created_at"] == "2026-11-21T02:50:00Z"
    # The Python attribute stays a datetime; only JSON gains the suffix.
    assert isinstance(item.created_at, datetime)


def test_resource_last_backup_at_serializes_with_z_and_none_stays_null() -> None:
    base = dict(
        resource_id="r1",
        resource_type="ec2",
        region="us-east-1",
        status="running",
        utilization_pct=10.0,
        backup_status="protected",
        monthly_cost_usd=1.0,
    )
    with_backup = ResourceItem(
        **base, last_backup_at=datetime(2026, 11, 20, 8, 0, 0)
    )
    assert json.loads(with_backup.model_dump_json())["last_backup_at"] == (
        "2026-11-20T08:00:00Z"
    )
    without_backup = ResourceItem(**base, last_backup_at=None)
    assert json.loads(without_backup.model_dump_json())["last_backup_at"] is None


def test_traffic_timestamp_serializes_with_z() -> None:
    point = TrafficTimelinePoint(
        timestamp=datetime(2026, 11, 20, 18, 0, 0),
        total_requests=1,
        bot_requests=0,
        avg_cpu_pct=1.0,
        network_out_gb=0.0,
    )
    assert json.loads(point.model_dump_json())["timestamp"] == "2026-11-20T18:00:00Z"


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    """App client on an isolated seeded SQLite DB (lifespan runs)."""
    test_engine = build_engine(f"sqlite:///{(tmp_path / 'dt_test.db').as_posix()}")
    test_factory = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(database, "SessionLocal", test_factory)

    def override_get_db() -> Generator[Session, None, None]:
        db = test_factory()
        try:
            yield db
        finally:
            db.close()

    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides = previous


def test_api_datetime_fields_end_with_z(client: TestClient) -> None:
    alerts = client.get("/api/v1/alerts").json()["alerts"]
    assert alerts, "seeded DB should produce alerts"
    for alert in alerts:
        assert alert["created_at"].endswith("Z"), alert["created_at"]

    recommendations = client.get("/api/v1/recommendations").json()["recommendations"]
    assert recommendations, "seeded DB should produce recommendations"
    for rec in recommendations:
        assert rec["created_at"].endswith("Z"), rec["created_at"]
        assert rec["updated_at"].endswith("Z"), rec["updated_at"]

    resources = client.get("/api/v1/resources").json()["resources"]
    for resource in resources:
        if resource["last_backup_at"] is not None:
            assert resource["last_backup_at"].endswith("Z"), resource["last_backup_at"]

    traffic = client.get("/api/v1/traffic").json()["request_rate_timeline"]
    assert traffic, "mock provider should produce a traffic timeline"
    for point in traffic:
        assert point["timestamp"].endswith("Z"), point["timestamp"]

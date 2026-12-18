"""Tests for the health endpoint and initial database schema."""

from datetime import datetime, timezone

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models import SuiteBatch, TestRun


def test_health_check_returns_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "flaky-test-investigator",
        "schema_version": "1",
    }


def test_duplicate_test_run_within_batch_raises_integrity_error(
    db_session: Session,
) -> None:
    batch = SuiteBatch(
        repository="demo-commerce",
        suite_run_id="suite-001",
        commit_sha="abc123",
        environment="local",
        execution_mode="sequential",
        started_at=datetime(2026, 12, 16, 10, 30, tzinfo=timezone.utc),
    )
    db_session.add(batch)
    db_session.flush()

    first_run = TestRun(
        batch_id=batch.id,
        repository="demo-commerce",
        test_id="tests/test_checkout.py::test_checkout_creates_order",
        attempt=1,
        status="failed",
        duration_ms=5200,
        error_message="Expected 1 order, found 0",
    )
    duplicate_run = TestRun(
        batch_id=batch.id,
        repository="demo-commerce",
        test_id="tests/test_checkout.py::test_checkout_creates_order",
        attempt=1,
        status="failed",
        duration_ms=5200,
    )
    db_session.add_all([first_run, duplicate_run])

    with pytest.raises(IntegrityError):
        db_session.commit()


"""Tests for POST /api/v1/test-runs/batches and prepared fixture ingestion."""

import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import SuiteBatch, TestRun

FIXTURE_PATH = Path(__file__).resolve().parents[2] / "fixtures" / "sample_batch.json"


def _load_sample_payload() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def test_ingest_new_batch_from_prepared_fixture(
    client: TestClient, db_session: Session
) -> None:
    payload = _load_sample_payload()

    response = client.post("/api/v1/test-runs/batches", json=payload)

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "created"
    assert body["repository"] == "demo-commerce"
    assert body["suite_run_id"] == "2026-12-16T10-30-00Z-abc123-01"
    assert body["inserted_count"] == 3
    assert body["duplicate_count"] == 0
    assert body["batch_id"]

    stored_batches = db_session.execute(select(SuiteBatch)).scalars().all()
    stored_runs = db_session.execute(select(TestRun)).scalars().all()
    assert len(stored_batches) == 1
    assert len(stored_runs) == 3


def test_retrying_identical_batch_is_idempotent(
    client: TestClient, db_session: Session
) -> None:
    payload = _load_sample_payload()

    first = client.post("/api/v1/test-runs/batches", json=payload)
    second = client.post("/api/v1/test-runs/batches", json=payload)

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json() == {
        "status": "duplicate",
        "batch_id": first.json()["batch_id"],
        "repository": "demo-commerce",
        "suite_run_id": "2026-12-16T10-30-00Z-abc123-01",
        "inserted_count": 0,
        "duplicate_count": 3,
    }

    stored_runs = db_session.execute(select(TestRun)).scalars().all()
    assert len(stored_runs) == 3


def test_reusing_suite_run_id_with_different_data_returns_409(
    client: TestClient,
) -> None:
    payload = _load_sample_payload()
    assert client.post("/api/v1/test-runs/batches", json=payload).status_code == 201

    conflicting_payload = _load_sample_payload()
    conflicting_payload["commit_sha"] = "def456"
    response = client.post("/api/v1/test-runs/batches", json=conflicting_payload)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "BATCH_CONFLICT"


def test_unsupported_schema_version_returns_422_envelope(
    client: TestClient,
) -> None:
    payload = _load_sample_payload()
    payload["schema_version"] = "2"

    response = client.post("/api/v1/test-runs/batches", json=payload)

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert "Unsupported schema_version" in body["error"]["message"]


def test_duplicate_test_attempt_within_same_batch_returns_422(
    client: TestClient,
) -> None:
    payload = _load_sample_payload()
    payload["tests"].append(dict(payload["tests"][0]))

    response = client.post("/api/v1/test-runs/batches", json=payload)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_malformed_json_returns_400_invalid_json(client: TestClient) -> None:
    response = client.post(
        "/api/v1/test-runs/batches",
        content="{not-valid-json",
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_JSON"


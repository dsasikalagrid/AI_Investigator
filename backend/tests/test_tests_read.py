"""Tests for GET /api/v1/tests and GET /api/v1/tests/runs."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "fixtures"


def _load_fixture(filename: str) -> dict:
    return json.loads((FIXTURES_DIR / filename).read_text(encoding="utf-8"))


def test_list_tests_empty_database(client: TestClient) -> None:
    response = client.get("/api/v1/tests")

    assert response.status_code == 200
    assert response.json() == {"tests": []}


def test_single_failed_run_is_not_labeled_flaky(client: TestClient) -> None:
    batch = _load_fixture("sample_batch.json")
    assert client.post("/api/v1/test-runs/batches", json=batch).status_code == 201

    response = client.get("/api/v1/tests", params={"repository": "demo-commerce"})

    assert response.status_code == 200
    by_id = {item["test_id"]: item for item in response.json()["tests"]}
    checkout = by_id["tests/test_checkout.py::test_checkout_creates_order"]
    assert checkout["total_runs"] == 1
    assert checkout["failed_count"] == 1
    assert checkout["classification"] == "insufficient_data"


def test_mixed_runs_across_batches_classify_as_suspected_flaky(
    client: TestClient,
) -> None:
    fail_batch = _load_fixture("sample_batch.json")
    pass_batch = _load_fixture("sample_batch_sequential_pass.json")
    assert client.post("/api/v1/test-runs/batches", json=fail_batch).status_code == 201
    assert client.post("/api/v1/test-runs/batches", json=pass_batch).status_code == 201

    response = client.get("/api/v1/tests")

    assert response.status_code == 200
    by_id = {item["test_id"]: item for item in response.json()["tests"]}

    checkout = by_id["tests/test_checkout.py::test_checkout_creates_order"]
    assert checkout["total_runs"] == 2
    assert checkout["passed_count"] == 1
    assert checkout["failed_count"] == 1
    assert checkout["classification"] == "suspected_flaky"
    assert checkout["last_status"] == "passed"

    login = by_id["tests/test_auth.py::test_login_succeeds"]
    assert login["classification"] == "consistent_pass"

    skipped = by_id["tests/test_checkout.py::test_discount_coupon_expired"]
    assert skipped["classification"] == "insufficient_data"


def test_list_tests_filters_by_repository(client: TestClient) -> None:
    commerce_batch = _load_fixture("sample_batch.json")
    other_batch = _load_fixture("sample_batch.json")
    other_batch["repository"] = "billing-service"
    other_batch["suite_run_id"] = "billing-01"

    assert client.post("/api/v1/test-runs/batches", json=commerce_batch).status_code == 201
    assert client.post("/api/v1/test-runs/batches", json=other_batch).status_code == 201

    response = client.get("/api/v1/tests", params={"repository": "billing-service"})

    assert response.status_code == 200
    tests = response.json()["tests"]
    assert len(tests) == 3
    assert all(item["repository"] == "billing-service" for item in tests)


def test_get_test_runs_returns_full_history_newest_first(client: TestClient) -> None:
    fail_batch = _load_fixture("sample_batch.json")
    pass_batch = _load_fixture("sample_batch_sequential_pass.json")
    assert client.post("/api/v1/test-runs/batches", json=fail_batch).status_code == 201
    assert client.post("/api/v1/test-runs/batches", json=pass_batch).status_code == 201

    response = client.get(
        "/api/v1/tests/runs",
        params={
            "repository": "demo-commerce",
            "test_id": "tests/test_checkout.py::test_checkout_creates_order",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["repository"] == "demo-commerce"
    assert len(body["runs"]) == 2

    newest, older = body["runs"]
    assert newest["status"] == "passed"
    assert newest["execution_mode"] == "sequential"
    assert newest["duration_ms"] == 410
    assert older["status"] == "failed"
    assert older["execution_mode"] == "parallel"
    assert older["error_message"] == "AssertionError: Expected 1 order, found 0"
    assert older["logs"] == "POST /orders -> 201\nGET /orders -> []"


def test_get_test_runs_unknown_test_returns_404(client: TestClient) -> None:
    response = client.get(
        "/api/v1/tests/runs",
        params={
            "repository": "demo-commerce",
            "test_id": "tests/test_missing.py::test_nope",
        },
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "TEST_NOT_FOUND"


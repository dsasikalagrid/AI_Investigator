"""Tests for deterministic evidence analysis and GET /api/v1/tests/facts."""

from datetime import datetime, timezone
import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.analysis import analyze_test_runs
from backend.app.schemas import TestRunDetailItem

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "fixtures"


def _make_run(
    *,
    run_id: str,
    status: str,
    duration_ms: int,
    commit_sha: str = "abc123",
    environment: str = "local",
    execution_mode: str = "sequential",
    error_message: str | None = None,
    stack_trace: str | None = None,
    logs: str | None = None,
    truncated: bool = False,
) -> TestRunDetailItem:
    return TestRunDetailItem(
        run_id=run_id,
        batch_id=f"batch-{run_id}",
        suite_run_id=f"suite-{run_id}",
        commit_sha=commit_sha,
        branch="main",
        environment=environment,
        execution_mode=execution_mode,  # type: ignore[arg-type]
        started_at=datetime(2026, 12, 16, 10, 30, tzinfo=timezone.utc),
        attempt=1,
        status=status,  # type: ignore[arg-type]
        duration_ms=duration_ms,
        error_message=error_message,
        stack_trace=stack_trace,
        logs=logs,
        truncated=truncated,
    )


def test_analyze_mixed_runs_computes_exact_patterns() -> None:
    runs = [
        _make_run(run_id="r1", status="passed", duration_ms=400, execution_mode="sequential"),
        _make_run(run_id="r2", status="passed", duration_ms=420, execution_mode="sequential"),
        _make_run(run_id="r3", status="passed", duration_ms=410, execution_mode="sequential"),
        _make_run(
            run_id="r4",
            status="failed",
            duration_ms=5150,
            execution_mode="parallel",
            error_message="Expected 1 order, found 0",
            logs="GET /orders -> []",
        ),
        _make_run(
            run_id="r5",
            status="failed",
            duration_ms=5250,
            execution_mode="parallel",
            error_message="Expected 1 order, found 0",
            stack_trace="AssertionError",
        ),
    ]

    facts = analyze_test_runs(
        "demo-commerce",
        "tests/test_checkout.py::test_checkout_creates_order",
        runs,
    )

    assert facts.total_runs == 5
    assert facts.failure_rate == 0.4
    assert facts.flakiness_label == "suspected_flaky"
    assert facts.duration_stats_ms.passed_median == 410.0
    assert facts.duration_stats_ms.failed_median == 5200.0
    assert facts.duration_stats_ms.min == 400
    assert facts.duration_stats_ms.max == 5250
    assert facts.by_execution_mode["sequential"].passed == 3
    assert facts.by_execution_mode["sequential"].failed == 0
    assert facts.by_execution_mode["parallel"].failed == 2
    assert facts.same_commit_mixed_outcomes is True
    assert len(facts.error_clusters) == 1
    assert facts.error_clusters[0].count == 2
    assert facts.error_clusters[0].run_ids == ["r4", "r5"]
    assert facts.missing_signals == []


def test_analyze_single_failed_run_reports_insufficient_data_and_missing_logs() -> None:
    runs = [
        _make_run(
            run_id="r1",
            status="failed",
            duration_ms=1500,
            error_message="TimeoutError",
            truncated=True,
        )
    ]

    facts = analyze_test_runs("demo-commerce", "tests/test_checkout.py::test_one", runs)

    assert facts.flakiness_label == "insufficient_data"
    assert facts.failure_rate == 1.0
    assert facts.duration_stats_ms.passed_median is None
    assert facts.duration_stats_ms.failed_median == 1500.0
    assert facts.same_commit_mixed_outcomes is False
    assert "Fewer than 2 non-skipped runs recorded." in facts.missing_signals
    assert "1 failing/error run(s) have no logs or stack trace." in facts.missing_signals
    assert "1 run(s) had logs or stack trace truncated at 64 KB." in facts.missing_signals


def test_analyze_all_skipped_runs_has_none_failure_rate() -> None:
    runs = [_make_run(run_id="r1", status="skipped", duration_ms=5)]

    facts = analyze_test_runs("demo-commerce", "tests/test_skip.py::test_skip", runs)

    assert facts.flakiness_label == "insufficient_data"
    assert facts.failure_rate is None


def test_facts_endpoint_returns_facts_and_404_when_missing(client: TestClient) -> None:
    missing = client.get(
        "/api/v1/tests/facts",
        params={"repository": "demo-commerce", "test_id": "tests/missing.py::test_x"},
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "TEST_NOT_FOUND"

    fail_batch = json.loads((FIXTURES_DIR / "sample_batch.json").read_text(encoding="utf-8"))
    pass_batch = json.loads(
        (FIXTURES_DIR / "sample_batch_sequential_pass.json").read_text(encoding="utf-8")
    )
    assert client.post("/api/v1/test-runs/batches", json=fail_batch).status_code == 201
    assert client.post("/api/v1/test-runs/batches", json=pass_batch).status_code == 201

    resp = client.get(
        "/api/v1/tests/facts",
        params={
            "repository": "demo-commerce",
            "test_id": "tests/test_checkout.py::test_checkout_creates_order",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["flakiness_label"] == "suspected_flaky"
    assert body["failure_rate"] == 0.5
    assert body["same_commit_mixed_outcomes"] is True
    assert body["duration_stats_ms"]["passed_median"] == 410.0
    assert body["duration_stats_ms"]["failed_median"] == 5200.0


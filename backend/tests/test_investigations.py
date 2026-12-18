"""Tests for AI investigation workflow, citation validator, tools, and feedback."""

from datetime import datetime, timezone
import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from backend.app.analysis import analyze_test_runs
from backend.app.investigation.service import run_investigation
from backend.app.investigation.tools import EvidenceToolbox
from backend.app.investigation.validator import (
    InvestigationValidationError,
    validate_investigation_report,
)
from backend.app.schemas import (
    EvidenceRef,
    InvestigationHypothesis,
    InvestigationReport,
    TestRunDetailItem,
)

FIXTURES_DIR = Path(__file__).resolve().parents[2] / "fixtures"


def _make_run(
    *,
    run_id: str,
    status: str,
    duration_ms: int,
    execution_mode: str = "parallel",
    error_message: str | None = None,
    logs: str | None = None,
) -> TestRunDetailItem:
    return TestRunDetailItem(
        run_id=run_id,
        batch_id=f"batch-{run_id}",
        suite_run_id=f"suite-{run_id}",
        commit_sha="abc123",
        branch="main",
        environment="local",
        execution_mode=execution_mode,  # type: ignore[arg-type]
        started_at=datetime(2026, 12, 16, 10, 30, tzinfo=timezone.utc),
        attempt=1,
        status=status,  # type: ignore[arg-type]
        duration_ms=duration_ms,
        error_message=error_message,
        stack_trace=None,
        logs=logs,
        truncated=False,
    )


def test_evidence_toolbox_tools_return_bounded_evidence() -> None:
    runs = [
        _make_run(
            run_id="r-fail",
            status="failed",
            duration_ms=5200,
            execution_mode="parallel",
            error_message="Expected 1 order, found 0",
            logs="POST /orders -> 201\nGET /orders -> []",
        ),
        _make_run(
            run_id="r-pass",
            status="passed",
            duration_ms=410,
            execution_mode="sequential",
            logs="POST /orders -> 201\nGET /orders -> [order_1]",
        ),
    ]
    toolbox = EvidenceToolbox(runs)

    assert toolbox.get_run_details("r-fail")["status"] == "failed"  # type: ignore[index]
    assert toolbox.get_run_details("other-test-run") is None

    matches = toolbox.search_run_logs("GET /orders")
    assert len(matches) == 2

    diff = toolbox.compare_runs("r-fail", "r-pass")
    assert diff is not None
    assert "execution_mode" in diff["changed_fields"]
    assert diff["duration_diff_ms"] == 4790


def test_validator_rejects_unknown_run_id_and_fabricated_excerpt() -> None:
    runs = [
        _make_run(
            run_id="r1",
            status="failed",
            duration_ms=5200,
            error_message="Expected 1 order, found 0",
            logs="GET /orders -> []",
        ),
        _make_run(run_id="r2", status="passed", duration_ms=410, execution_mode="sequential"),
    ]
    facts = analyze_test_runs("demo-commerce", "tests/test_checkout.py::test_x", runs)

    bad_run_report = InvestigationReport(
        summary="Test failed.",
        insufficient_evidence=False,
        hypotheses=[
            InvestigationHypothesis(
                title="Race condition",
                likelihood="high",
                reasoning="See run.",
                evidence_refs=[
                    EvidenceRef(run_id="non-existent-run", field="logs", excerpt="GET /orders")
                ],
            )
        ],
        missing_or_contradictory_evidence=[],
        suggested_next_check="Run again.",
    )
    with pytest.raises(InvestigationValidationError, match="unknown run_id"):
        validate_investigation_report(bad_run_report, facts, runs)

    bad_excerpt_report = InvestigationReport(
        summary="Test failed.",
        insufficient_evidence=False,
        hypotheses=[
            InvestigationHypothesis(
                title="DB crash",
                likelihood="high",
                reasoning="Fake quote.",
                evidence_refs=[
                    EvidenceRef(
                        run_id="r1",
                        field="logs",
                        excerpt="FATAL: database exploded",
                    )
                ],
            )
        ],
        missing_or_contradictory_evidence=[],
        suggested_next_check="Run again.",
    )
    with pytest.raises(InvestigationValidationError, match="was not found"):
        validate_investigation_report(bad_excerpt_report, facts, runs)


def test_validator_enforces_insufficient_evidence_guardrail() -> None:
    runs = [_make_run(run_id="r1", status="failed", duration_ms=500, error_message="Boom")]
    facts = analyze_test_runs("demo-commerce", "tests/test_checkout.py::test_one", runs)

    dishonest_report = InvestigationReport(
        summary="Definitely flaky.",
        insufficient_evidence=False,
        hypotheses=[],
        missing_or_contradictory_evidence=[],
        suggested_next_check="Fix it.",
    )
    with pytest.raises(InvestigationValidationError, match="insufficient_evidence"):
        validate_investigation_report(dishonest_report, facts, runs)


def test_investigation_api_lifecycle_and_feedback(client: TestClient) -> None:
    fail_batch = json.loads((FIXTURES_DIR / "sample_batch.json").read_text(encoding="utf-8"))
    pass_batch = json.loads(
        (FIXTURES_DIR / "sample_batch_sequential_pass.json").read_text(encoding="utf-8")
    )
    assert client.post("/api/v1/test-runs/batches", json=fail_batch).status_code == 201
    assert client.post("/api/v1/test-runs/batches", json=pass_batch).status_code == 201

    test_id = "tests/test_checkout.py::test_checkout_creates_order"
    create_resp = client.post(
        "/api/v1/investigations",
        json={"repository": "demo-commerce", "test_id": test_id},
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    inv_id = created["investigation_id"]
    assert created["report"]["insufficient_evidence"] is False
    assert created["report"]["hypotheses"]
    assert "parallel" in created["report"]["hypotheses"][0]["title"].lower()
    assert created["report"]["hypotheses"][0]["evidence_refs"]
    assert created["report"]["missing_or_contradictory_evidence"]
    assert created["feedback"]["status"] == "unresolved"
    assert any(call.startswith("compare_runs") for call in created["tools_used"])

    list_resp = client.get(
        "/api/v1/investigations",
        params={"repository": "demo-commerce", "test_id": test_id},
    )
    assert list_resp.status_code == 200
    assert len(list_resp.json()["investigations"]) == 1

    feedback_resp = client.patch(
        f"/api/v1/investigations/{inv_id}/feedback",
        json={"status": "confirmed", "note": "Verified shared DB table in -n 4"},
    )
    assert feedback_resp.status_code == 200
    fb = feedback_resp.json()["feedback"]
    assert fb["status"] == "confirmed"
    assert fb["note"] == "Verified shared DB table in -n 4"
    assert fb["updated_at"] is not None


def test_single_run_investigation_marks_insufficient_evidence(
    client: TestClient,
) -> None:
    batch = json.loads((FIXTURES_DIR / "sample_batch.json").read_text(encoding="utf-8"))
    assert client.post("/api/v1/test-runs/batches", json=batch).status_code == 201

    resp = client.post(
        "/api/v1/investigations",
        json={
            "repository": "demo-commerce",
            "test_id": "tests/test_checkout.py::test_checkout_creates_order",
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["facts"]["flakiness_label"] == "insufficient_data"
    assert body["report"]["insufficient_evidence"] is True
    assert body["report"]["missing_or_contradictory_evidence"]


def test_invalid_agent_output_is_rejected_before_saving(
    db_session: Session, client: TestClient
) -> None:
    batch = json.loads((FIXTURES_DIR / "sample_batch.json").read_text(encoding="utf-8"))
    assert client.post("/api/v1/test-runs/batches", json=batch).status_code == 201

    class BrokenAgent:
        def investigate(self, facts, runs, toolbox):
            return (
                InvestigationReport(
                    summary="Fabricated run citation.",
                    insufficient_evidence=True,
                    hypotheses=[
                        InvestigationHypothesis(
                            title="Ghost error",
                            likelihood="high",
                            reasoning="Invented.",
                            evidence_refs=[
                                EvidenceRef(run_id="fake-id", field="logs", excerpt="nope")
                            ],
                        )
                    ],
                    missing_or_contradictory_evidence=["Missing"],
                    suggested_next_check="Check.",
                ),
                [],
                "broken_mock",
            )

    with pytest.raises(InvestigationValidationError):
        run_investigation(
            db_session,
            repository="demo-commerce",
            test_id="tests/test_checkout.py::test_checkout_creates_order",
            agent=BrokenAgent(),
        )


def test_feedback_for_unknown_investigation_returns_404(client: TestClient) -> None:
    resp = client.patch(
        "/api/v1/investigations/missing-id/feedback",
        json={"status": "rejected"},
    )
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "INVESTIGATION_NOT_FOUND"


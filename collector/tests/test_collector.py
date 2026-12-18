"""Tests for pytest-json-report parsing and collector CLI upload behavior."""

import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import pytest

from backend.app.config import Settings
from backend.app.db import Base
from backend.app.main import create_app
from collector.cli import main
from collector.parser import MAX_DETAIL_TEXT_CHARS, build_batch_payload, truncate_tail

SAMPLE_REPORT_PATH = (
    Path(__file__).resolve().parents[2] / "fixtures" / "sample_pytest_report.json"
)


def test_parse_pytest_json_report_normalizes_outcomes_and_logs() -> None:
    raw = json.loads(SAMPLE_REPORT_PATH.read_text(encoding="utf-8"))

    payload = build_batch_payload(
        raw,
        repository="demo-commerce",
        suite_run_id="suite-json-01",
        commit_sha="abc123",
        branch="main",
        environment="local",
        execution_mode="parallel",
    )

    assert payload["schema_version"] == "1"
    assert payload["started_at"] == "2025-12-16T10:30:00Z"
    assert payload["finished_at"] == "2025-12-16T10:30:06.450000Z"
    assert len(payload["tests"]) == 4

    by_id = {item["test_id"]: item for item in payload["tests"]}
    assert by_id["tests/test_auth.py::test_login_succeeds"]["status"] == "passed"
    assert by_id["tests/test_auth.py::test_login_succeeds"]["duration_ms"] == 140

    checkout = by_id["tests/test_checkout.py::test_checkout_creates_order"]
    assert checkout["status"] == "failed"
    assert checkout["error_message"] == "AssertionError: Expected 1 order, found 0"
    assert "POST /orders -> 201" in (checkout["logs"] or "")
    assert "[WARNING] orders: order lookup returned empty list" in (checkout["logs"] or "")
    assert checkout["truncated"] is False

    setup_err = by_id["tests/test_cart.py::test_cart_db_fixture"]
    assert setup_err["status"] == "error"
    assert setup_err["error_message"] == "RuntimeError: DB fixture failed"

    assert by_id["tests/test_checkout.py::test_discount_coupon_expired"]["status"] == "skipped"


def test_truncate_tail_keeps_latest_lines_and_sets_flag() -> None:
    oversized = ("A" * 5000) + ("Z" * MAX_DETAIL_TEXT_CHARS)

    trimmed, was_truncated = truncate_tail(oversized, MAX_DETAIL_TEXT_CHARS)

    assert was_truncated is True
    assert trimmed is not None
    assert len(trimmed) == MAX_DETAIL_TEXT_CHARS
    assert trimmed == "Z" * MAX_DETAIL_TEXT_CHARS


def test_cli_uploads_real_report_into_fastapi_backend(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_file = tmp_path / "collector_test.db"
    app = create_app(Settings(database_url=f"sqlite:///{db_file}"))
    Base.metadata.create_all(bind=app.state.engine)

    try:
        with TestClient(app) as client:
            exit_code = main(
                [
                    "--report",
                    str(SAMPLE_REPORT_PATH),
                    "--repository",
                    "demo-commerce",
                    "--environment",
                    "local",
                    "--execution-mode",
                    "parallel",
                    "--suite-run-id",
                    "cli-suite-01",
                    "--commit-sha",
                    "abc123",
                    "--api-url",
                    "http://testserver",
                ],
                client=client,
            )

            assert exit_code == 0
            out = capsys.readouterr().out
            assert "status=created" in out
            assert "inserted=4" in out

            # Confirm the backend actually stored and classifies the uploaded tests.
            tests_resp = client.get("/api/v1/tests", params={"repository": "demo-commerce"})
            assert tests_resp.status_code == 200
            assert len(tests_resp.json()["tests"]) == 4
    finally:
        app.state.engine.dispose()


def test_cli_exits_nonzero_on_api_error_without_claiming_success(
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fail_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            422,
            json={"error": {"code": "VALIDATION_ERROR", "message": "bad payload"}},
        )

    transport = httpx.MockTransport(fail_handler)
    with httpx.Client(transport=transport, base_url="http://testserver") as client:
        exit_code = main(
            [
                "--report",
                str(SAMPLE_REPORT_PATH),
                "--repository",
                "demo-commerce",
                "--suite-run-id",
                "cli-fail-01",
                "--commit-sha",
                "abc123",
                "--api-url",
                "http://testserver",
            ],
            client=client,
        )

    assert exit_code == 1
    captured = capsys.readouterr()
    assert "Uploaded batch" not in captured.out
    assert "422" in captured.err


def test_cli_exits_nonzero_when_report_file_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "does_not_exist.json"
    exit_code = main(
        [
            "--report",
            str(missing),
            "--repository",
            "demo-commerce",
        ]
    )

    assert exit_code == 1
    assert "report file not found" in capsys.readouterr().err

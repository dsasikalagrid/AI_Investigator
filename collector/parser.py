"""Parse pytest-json-report files into the investigator batch contract."""

from datetime import datetime, timezone
from typing import Any

MAX_ERROR_MESSAGE_CHARS = 4096
MAX_DETAIL_TEXT_CHARS = 65536


class ReportParseError(ValueError):
    """Raised when a pytest-json-report file is missing expected fields or tests."""


def truncate_tail(text: str | None, max_chars: int) -> tuple[str | None, bool]:
    """Keep the trailing max_chars of text so final error lines stay intact."""
    if text is None or text == "":
        return None, False
    if len(text) <= max_chars:
        return text, False
    return text[-max_chars:], True


def _format_log_records(records: Any) -> list[str]:
    if not isinstance(records, list):
        return []
    lines: list[str] = []
    for entry in records:
        if isinstance(entry, dict):
            level = entry.get("levelname", "INFO")
            name = entry.get("name", "")
            msg = entry.get("msg", "")
            prefix = f"[{level}]" + (f" {name}:" if name else "")
            lines.append(f"{prefix} {msg}".strip())
        elif entry is not None:
            lines.append(str(entry))
    return lines


def _extract_logs(test_entry: dict[str, Any]) -> str | None:
    chunks: list[str] = []
    for phase_name in ("setup", "call", "teardown"):
        phase = test_entry.get(phase_name)
        if not isinstance(phase, dict):
            continue
        stdout = phase.get("stdout")
        if isinstance(stdout, str) and stdout.strip():
            chunks.append(f"[{phase_name} stdout]\n{stdout.rstrip()}")
        stderr = phase.get("stderr")
        if isinstance(stderr, str) and stderr.strip():
            chunks.append(f"[{phase_name} stderr]\n{stderr.rstrip()}")
        log_lines = _format_log_records(phase.get("log"))
        if log_lines:
            chunks.append(f"[{phase_name} log]\n" + "\n".join(log_lines))
    return "\n\n".join(chunks) if chunks else None


def _normalize_status(test_entry: dict[str, Any]) -> str:
    raw_outcome = str(test_entry.get("outcome", "")).lower()
    setup = test_entry.get("setup")
    teardown = test_entry.get("teardown")
    setup_failed = isinstance(setup, dict) and setup.get("outcome") == "failed"
    teardown_failed = isinstance(teardown, dict) and teardown.get("outcome") == "failed"

    if raw_outcome == "error" or setup_failed or teardown_failed:
        return "error"
    if raw_outcome in ("passed", "xpassed"):
        return "passed"
    if raw_outcome == "failed":
        return "failed"
    if raw_outcome in ("skipped", "xfailed"):
        return "skipped"
    raise ReportParseError(
        f"Unsupported outcome '{raw_outcome}' for test '{test_entry.get('nodeid')}'."
    )


def _extract_failure_details(
    test_entry: dict[str, Any],
) -> tuple[str | None, str | None]:
    for phase_name in ("setup", "call", "teardown"):
        phase = test_entry.get(phase_name)
        if not isinstance(phase, dict):
            continue
        if phase.get("outcome") not in ("failed", "error"):
            continue

        longrepr = phase.get("longrepr")
        stack_trace = str(longrepr) if longrepr is not None else None

        crash = phase.get("crash")
        error_message: str | None = None
        if isinstance(crash, dict) and crash.get("message"):
            error_message = str(crash["message"])
        elif stack_trace:
            non_empty = [line.strip() for line in stack_trace.splitlines() if line.strip()]
            error_message = non_empty[-1] if non_empty else None

        if error_message and len(error_message) > MAX_ERROR_MESSAGE_CHARS:
            error_message = error_message[-MAX_ERROR_MESSAGE_CHARS:]
        return error_message, stack_trace

    return None, None


def _sum_duration_ms(test_entry: dict[str, Any]) -> int:
    total_seconds = 0.0
    for phase_name in ("setup", "call", "teardown"):
        phase = test_entry.get(phase_name)
        if isinstance(phase, dict) and isinstance(phase.get("duration"), (int, float)):
            total_seconds += float(phase["duration"])
    return max(0, round(total_seconds * 1000))


def _iso_from_epoch(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def build_batch_payload(
    report: dict[str, Any],
    *,
    repository: str,
    suite_run_id: str,
    commit_sha: str,
    environment: str,
    execution_mode: str,
    branch: str | None = None,
    runner_args: str | None = None,
) -> dict[str, Any]:
    """Convert a parsed pytest-json-report dict into a v1 batch API payload."""
    raw_tests = report.get("tests")
    if not isinstance(raw_tests, list) or not raw_tests:
        raise ReportParseError("Report contains no 'tests' entries to upload.")

    created_ts = report.get("created")
    started_epoch = (
        float(created_ts)
        if isinstance(created_ts, (int, float))
        else datetime.now(timezone.utc).timestamp()
    )
    duration_sec = report.get("duration")
    finished_at = (
        _iso_from_epoch(started_epoch + max(0.0, float(duration_sec)))
        if isinstance(duration_sec, (int, float))
        else None
    )

    tests_payload: list[dict[str, Any]] = []
    for entry in raw_tests:
        if not isinstance(entry, dict) or not entry.get("nodeid"):
            raise ReportParseError("Each test entry must be an object with 'nodeid'.")

        error_message, raw_trace = _extract_failure_details(entry)
        raw_logs = _extract_logs(entry)

        stack_trace, trace_truncated = truncate_tail(raw_trace, MAX_DETAIL_TEXT_CHARS)
        logs, logs_truncated = truncate_tail(raw_logs, MAX_DETAIL_TEXT_CHARS)

        tests_payload.append(
            {
                "test_id": str(entry["nodeid"]),
                "status": _normalize_status(entry),
                "duration_ms": _sum_duration_ms(entry),
                "attempt": 1,
                "error_message": error_message,
                "stack_trace": stack_trace,
                "logs": logs,
                "truncated": trace_truncated or logs_truncated,
            }
        )

    return {
        "schema_version": "1",
        "repository": repository,
        "suite_run_id": suite_run_id,
        "commit_sha": commit_sha,
        "branch": branch,
        "environment": environment,
        "execution_mode": execution_mode,
        "runner_args": runner_args,
        "started_at": _iso_from_epoch(started_epoch),
        "finished_at": finished_at,
        "tests": tests_payload,
    }


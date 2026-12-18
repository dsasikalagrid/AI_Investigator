"""CLI entrypoint for uploading pytest-json-report results to the investigator API."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from typing import Sequence
import uuid

import httpx

from collector.parser import ReportParseError, build_batch_payload


def _run_git(args: list[str], cwd: Path) -> str | None:
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
        value = completed.stdout.strip()
        return value or None
    except (OSError, subprocess.SubprocessError):
        return None


def detect_git_info(cwd: Path) -> tuple[str, str | None]:
    """Return (commit_sha, branch) from git in cwd, with safe fallbacks."""
    commit = _run_git(["rev-parse", "--short", "HEAD"], cwd) or "working-tree"
    branch = _run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd)
    return commit, branch


def default_suite_run_id(commit_sha: str) -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    short_uuid = uuid.uuid4().hex[:8]
    return f"{timestamp}-{commit_sha}-{short_uuid}"


def upload_batch(
    payload: dict,
    *,
    api_url: str,
    timeout: float = 15.0,
    client: httpx.Client | None = None,
) -> dict:
    """POST the batch payload to the investigator API or raise RuntimeError on failure."""
    endpoint = api_url.rstrip("/") + "/api/v1/test-runs/batches"
    try:
        if client is not None:
            response = client.post(endpoint, json=payload, timeout=timeout)
        else:
            with httpx.Client(timeout=timeout) as owned_client:
                response = owned_client.post(endpoint, json=payload)
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Failed to reach investigator API at {endpoint}: {exc}") from exc

    if response.status_code not in (200, 201):
        detail = response.text
        try:
            err_body = response.json()
            if isinstance(err_body, dict) and "error" in err_body:
                detail = f"{err_body['error'].get('code')}: {err_body['error'].get('message')}"
        except ValueError:
            pass
        raise RuntimeError(
            f"Upload rejected with HTTP {response.status_code}: {detail}"
        )

    return response.json()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="flaky-collect",
        description="Parse a pytest-json-report file and upload results to the investigator API.",
    )
    parser.add_argument("--report", required=True, help="Path to pytest-json-report JSON file.")
    parser.add_argument("--repository", required=True, help="Repository identifier (e.g. demo-commerce).")
    parser.add_argument("--environment", default="local", help="Environment label (default: local).")
    parser.add_argument(
        "--execution-mode",
        choices=("sequential", "parallel", "unknown"),
        default="unknown",
        help="How tests were executed.",
    )
    parser.add_argument(
        "--api-url",
        default="http://127.0.0.1:8000",
        help="Base URL of the investigator API (default: http://127.0.0.1:8000).",
    )
    parser.add_argument("--suite-run-id", default=None, help="Optional explicit suite_run_id.")
    parser.add_argument("--commit-sha", default=None, help="Optional commit SHA override.")
    parser.add_argument("--branch", default=None, help="Optional git branch override.")
    parser.add_argument("--runner-args", default=None, help="Optional pytest CLI args metadata.")
    parser.add_argument("--timeout", type=float, default=15.0, help="HTTP timeout in seconds.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the generated payload as JSON instead of uploading.",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    client: httpx.Client | None = None,
) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    report_path = Path(args.report)
    if not report_path.is_file():
        print(f"Error: report file not found: {report_path}", file=sys.stderr)
        return 1

    try:
        report_data = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Error: failed to read JSON report '{report_path}': {exc}", file=sys.stderr)
        return 1

    detected_commit, detected_branch = detect_git_info(report_path.parent)
    commit_sha = args.commit_sha or detected_commit
    branch = args.branch if args.branch is not None else detected_branch
    suite_run_id = args.suite_run_id or default_suite_run_id(commit_sha)

    try:
        payload = build_batch_payload(
            report_data,
            repository=args.repository,
            suite_run_id=suite_run_id,
            commit_sha=commit_sha,
            branch=branch,
            environment=args.environment,
            execution_mode=args.execution_mode,
            runner_args=args.runner_args,
        )
    except ReportParseError as exc:
        print(f"Error: invalid pytest report: {exc}", file=sys.stderr)
        return 1

    if args.dry_run:
        print(json.dumps(payload, indent=2))
        return 0

    try:
        result = upload_batch(
            payload,
            api_url=args.api_url,
            timeout=args.timeout,
            client=client,
        )
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(
        f"Uploaded batch {result.get('suite_run_id')} "
        f"(status={result.get('status')}, "
        f"inserted={result.get('inserted_count')}, "
        f"duplicates={result.get('duplicate_count')})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


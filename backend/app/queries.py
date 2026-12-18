"""Read-only database queries for listing tests and inspecting run histories."""

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import SuiteBatch, TestRun
from backend.app.schemas import (
    FlakinessClassification,
    TestRunDetailItem,
    TestSummaryItem,
)


class TestNotFoundError(Exception):
    """Raised when no runs exist for a requested (repository, test_id)."""

    def __init__(self, repository: str, test_id: str) -> None:
        self.repository = repository
        self.test_id = test_id
        super().__init__(
            f"No test runs found for repository='{repository}' and test_id='{test_id}'."
        )


def classify_runs(
    passed_count: int, failed_count: int, error_count: int
) -> FlakinessClassification:
    """Classify a test conservatively without ever flagging a single run as flaky."""
    failure_total = failed_count + error_count
    non_skipped_total = passed_count + failure_total
    if non_skipped_total < 2:
        return "insufficient_data"
    if passed_count > 0 and failure_total > 0:
        return "suspected_flaky"
    if failure_total == 0:
        return "consistent_pass"
    return "consistent_fail"


def list_tests(db: Session, repository: str | None = None) -> list[TestSummaryItem]:
    """Return aggregated summaries grouped by (repository, test_id), newest first."""
    stmt = (
        select(TestRun, SuiteBatch)
        .join(SuiteBatch, TestRun.batch_id == SuiteBatch.id)
        .order_by(
            SuiteBatch.started_at.desc(),
            TestRun.attempt.desc(),
            TestRun.created_at.desc(),
        )
    )
    if repository is not None:
        stmt = stmt.where(TestRun.repository == repository)

    rows = db.execute(stmt).all()

    grouped: dict[tuple[str, str], list[tuple[TestRun, SuiteBatch]]] = defaultdict(list)
    for run, batch in rows:
        grouped[(run.repository, run.test_id)].append((run, batch))

    summaries: list[TestSummaryItem] = []
    for (repo, test_id), entries in grouped.items():
        counts = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
        for run, _batch in entries:
            if run.status in counts:
                counts[run.status] += 1

        latest_run, latest_batch = entries[0]
        summaries.append(
            TestSummaryItem(
                repository=repo,
                test_id=test_id,
                total_runs=len(entries),
                passed_count=counts["passed"],
                failed_count=counts["failed"],
                error_count=counts["error"],
                skipped_count=counts["skipped"],
                classification=classify_runs(
                    passed_count=counts["passed"],
                    failed_count=counts["failed"],
                    error_count=counts["error"],
                ),
                last_status=latest_run.status,  # type: ignore[arg-type]
                last_run_at=latest_batch.started_at,
            )
        )

    summaries.sort(key=lambda item: item.last_run_at, reverse=True)
    return summaries


def get_test_runs(
    db: Session, repository: str, test_id: str
) -> list[TestRunDetailItem]:
    """Return full execution history for one (repository, test_id), newest first."""
    stmt = (
        select(TestRun, SuiteBatch)
        .join(SuiteBatch, TestRun.batch_id == SuiteBatch.id)
        .where(
            TestRun.repository == repository,
            TestRun.test_id == test_id,
        )
        .order_by(
            SuiteBatch.started_at.desc(),
            TestRun.attempt.desc(),
            TestRun.created_at.desc(),
        )
    )
    rows = db.execute(stmt).all()
    if not rows:
        raise TestNotFoundError(repository=repository, test_id=test_id)

    return [
        TestRunDetailItem(
            run_id=run.id,
            batch_id=batch.id,
            suite_run_id=batch.suite_run_id,
            commit_sha=batch.commit_sha,
            branch=batch.branch,
            environment=batch.environment,
            execution_mode=batch.execution_mode,  # type: ignore[arg-type]
            started_at=batch.started_at,
            attempt=run.attempt,
            status=run.status,  # type: ignore[arg-type]
            duration_ms=run.duration_ms,
            error_message=run.error_message,
            stack_trace=run.stack_trace,
            logs=run.logs,
            truncated=run.truncated,
        )
        for run, batch in rows
    ]


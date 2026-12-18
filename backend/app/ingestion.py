"""Business logic for idempotent test-run batch ingestion."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from backend.app.models import SuiteBatch, TestRun
from backend.app.schemas import BatchIngestRequest


class BatchConflictError(Exception):
    """Raised when a suite_run_id is reused with different metadata or results."""

    def __init__(self, suite_run_id: str, reason: str) -> None:
        self.suite_run_id = suite_run_id
        self.reason = reason
        super().__init__(
            f"suite_run_id '{suite_run_id}' already exists with conflicting data: {reason}"
        )


@dataclass(frozen=True)
class IngestResult:
    """Outcome of ingesting a BatchIngestRequest."""

    is_duplicate: bool
    batch_id: str
    repository: str
    suite_run_id: str
    inserted_count: int
    duplicate_count: int


def _find_existing_batch(db: Session, suite_run_id: str) -> SuiteBatch | None:
    stmt = (
        select(SuiteBatch)
        .options(selectinload(SuiteBatch.runs))
        .where(SuiteBatch.suite_run_id == suite_run_id)
    )
    return db.execute(stmt).scalar_one_or_none()


def _detect_conflict(existing: SuiteBatch, payload: BatchIngestRequest) -> str | None:
    """Return a human-readable mismatch reason if existing batch differs, else None."""
    metadata_checks = [
        ("repository", existing.repository, payload.repository),
        ("commit_sha", existing.commit_sha, payload.commit_sha),
        ("environment", existing.environment, payload.environment),
        ("execution_mode", existing.execution_mode, payload.execution_mode),
    ]
    for field_name, existing_val, incoming_val in metadata_checks:
        if existing_val != incoming_val:
            return f"{field_name} differs ('{existing_val}' vs '{incoming_val}')"

    existing_runs = {
        (run.test_id, run.attempt): (run.status, run.duration_ms)
        for run in existing.runs
    }
    incoming_runs = {
        (item.test_id, item.attempt): (item.status, item.duration_ms)
        for item in payload.tests
    }
    if existing_runs != incoming_runs:
        return "test executions differ from previously stored batch"

    return None


def _build_duplicate_result(
    existing: SuiteBatch, payload: BatchIngestRequest
) -> IngestResult:
    conflict_reason = _detect_conflict(existing, payload)
    if conflict_reason is not None:
        raise BatchConflictError(payload.suite_run_id, conflict_reason)

    return IngestResult(
        is_duplicate=True,
        batch_id=existing.id,
        repository=existing.repository,
        suite_run_id=existing.suite_run_id,
        inserted_count=0,
        duplicate_count=len(payload.tests),
    )


def ingest_batch(db: Session, payload: BatchIngestRequest) -> IngestResult:
    """Persist a new SuiteBatch and its TestRuns, or verify an idempotent retry."""
    existing = _find_existing_batch(db, payload.suite_run_id)
    if existing is not None:
        return _build_duplicate_result(existing, payload)

    batch = SuiteBatch(
        repository=payload.repository,
        suite_run_id=payload.suite_run_id,
        commit_sha=payload.commit_sha,
        branch=payload.branch,
        environment=payload.environment,
        execution_mode=payload.execution_mode,
        runner_args=payload.runner_args,
        started_at=payload.started_at,
        finished_at=payload.finished_at,
    )
    batch.runs = [
        TestRun(
            repository=payload.repository,
            test_id=item.test_id,
            attempt=item.attempt,
            status=item.status,
            duration_ms=item.duration_ms,
            error_message=item.error_message,
            stack_trace=item.stack_trace,
            logs=item.logs,
            truncated=item.truncated,
        )
        for item in payload.tests
    ]

    db.add(batch)
    try:
        db.commit()
    except IntegrityError:
        # Handle concurrent identical/conflicting uploads racing on suite_run_id.
        db.rollback()
        raced_existing = _find_existing_batch(db, payload.suite_run_id)
        if raced_existing is None:
            raise
        return _build_duplicate_result(raced_existing, payload)

    return IngestResult(
        is_duplicate=False,
        batch_id=batch.id,
        repository=batch.repository,
        suite_run_id=batch.suite_run_id,
        inserted_count=len(batch.runs),
        duplicate_count=0,
    )


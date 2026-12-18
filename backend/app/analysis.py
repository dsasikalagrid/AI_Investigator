"""Deterministic Python analysis for test execution histories."""

from collections import defaultdict
from collections.abc import Callable
from statistics import median

from sqlalchemy.orm import Session

from backend.app.queries import classify_runs, get_test_runs
from backend.app.schemas import (
    CommitOutcomeSummary,
    DurationStatsMs,
    ErrorCluster,
    OutcomeCounts,
    TestFactsSummary,
    TestRunDetailItem,
)


def _count_outcomes(runs: list[TestRunDetailItem]) -> OutcomeCounts:
    counts = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
    for run in runs:
        if run.status in counts:
            counts[run.status] += 1
    return OutcomeCounts(**counts)


def _group_outcomes(
    runs: list[TestRunDetailItem],
    key_fn: Callable[[TestRunDetailItem], str],
) -> dict[str, OutcomeCounts]:
    grouped: dict[str, list[TestRunDetailItem]] = defaultdict(list)
    for run in runs:
        grouped[key_fn(run)].append(run)
    return {key: _count_outcomes(items) for key, items in grouped.items()}


def _compute_duration_stats(runs: list[TestRunDetailItem]) -> DurationStatsMs:
    if not runs:
        return DurationStatsMs(
            passed_median=None, failed_median=None, min=None, max=None
        )

    all_durations = [run.duration_ms for run in runs]
    passed_durations = [run.duration_ms for run in runs if run.status == "passed"]
    failed_durations = [
        run.duration_ms for run in runs if run.status in ("failed", "error")
    ]

    return DurationStatsMs(
        passed_median=float(median(passed_durations)) if passed_durations else None,
        failed_median=float(median(failed_durations)) if failed_durations else None,
        min=min(all_durations),
        max=max(all_durations),
    )


def _cluster_errors(runs: list[TestRunDetailItem]) -> list[ErrorCluster]:
    by_message: dict[str, list[str]] = defaultdict(list)
    for run in runs:
        if run.status not in ("failed", "error"):
            continue
        message = (run.error_message or "").strip() or "<no error message recorded>"
        by_message[message].append(run.run_id)

    clusters = [
        ErrorCluster(error_message=msg, count=len(run_ids), run_ids=run_ids)
        for msg, run_ids in by_message.items()
    ]
    clusters.sort(key=lambda item: (-item.count, item.error_message))
    return clusters


def _collect_missing_signals(
    runs: list[TestRunDetailItem],
    flakiness_label: str,
) -> list[str]:
    signals: list[str] = []
    if flakiness_label == "insufficient_data":
        signals.append("Fewer than 2 non-skipped runs recorded.")

    failing_without_details = [
        run
        for run in runs
        if run.status in ("failed", "error")
        and not run.logs
        and not run.stack_trace
    ]
    if failing_without_details:
        signals.append(
            f"{len(failing_without_details)} failing/error run(s) have no logs or stack trace."
        )

    truncated_runs = [run for run in runs if run.truncated]
    if truncated_runs:
        signals.append(
            f"{len(truncated_runs)} run(s) had logs or stack trace truncated at 64 KB."
        )

    return signals


def analyze_test_runs(
    repository: str,
    test_id: str,
    runs: list[TestRunDetailItem],
) -> TestFactsSummary:
    """Compute objective counts, rates, durations, and condition breakdowns."""
    status_counts = _count_outcomes(runs)
    failures = status_counts.failed + status_counts.error
    non_skipped = status_counts.passed + failures
    failure_rate = round(failures / non_skipped, 4) if non_skipped > 0 else None

    flakiness_label = classify_runs(
        passed_count=status_counts.passed,
        failed_count=status_counts.failed,
        error_count=status_counts.error,
    )

    by_environment = _group_outcomes(runs, lambda run: run.environment)
    by_execution_mode = _group_outcomes(runs, lambda run: run.execution_mode)

    commit_buckets = _group_outcomes(runs, lambda run: run.commit_sha)
    by_commit = [
        CommitOutcomeSummary(
            commit_sha=sha,
            passed=counts.passed,
            failed=counts.failed,
            error=counts.error,
            skipped=counts.skipped,
        )
        for sha, counts in commit_buckets.items()
    ]
    same_commit_mixed = any(
        item.passed > 0 and (item.failed + item.error) > 0 for item in by_commit
    )

    return TestFactsSummary(
        repository=repository,
        test_id=test_id,
        total_runs=len(runs),
        status_counts=status_counts,
        failure_rate=failure_rate,
        flakiness_label=flakiness_label,
        duration_stats_ms=_compute_duration_stats(runs),
        by_environment=by_environment,
        by_execution_mode=by_execution_mode,
        by_commit=by_commit,
        same_commit_mixed_outcomes=same_commit_mixed,
        error_clusters=_cluster_errors(runs),
        missing_signals=_collect_missing_signals(runs, flakiness_label),
    )


def get_test_facts(
    db: Session, repository: str, test_id: str
) -> TestFactsSummary:
    """Load runs from SQLite and return deterministic TestFactsSummary."""
    runs = get_test_runs(db, repository=repository, test_id=test_id)
    return analyze_test_runs(repository=repository, test_id=test_id, runs=runs)


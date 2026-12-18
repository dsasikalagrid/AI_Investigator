"""Pluggable investigator interface plus a deterministic mock agent."""

from typing import Protocol

from backend.app.investigation.tools import EvidenceToolbox
from backend.app.schemas import (
    EvidenceRef,
    InvestigationHypothesis,
    InvestigationReport,
    TestFactsSummary,
    TestRunDetailItem,
)


class InvestigationAgent(Protocol):
    """Interface that any LLM-backed or mock investigator must implement."""

    def investigate(
        self,
        facts: TestFactsSummary,
        runs: list[TestRunDetailItem],
        toolbox: EvidenceToolbox,
    ) -> tuple[InvestigationReport, list[str], str]:
        """Return (report, tools_used, provider_name)."""


def _first_excerpt(run: TestRunDetailItem) -> EvidenceRef | None:
    for field in ("error_message", "logs", "stack_trace"):
        raw = getattr(run, field)
        if raw and str(raw).strip():
            first_line = next(
                (line.strip() for line in str(raw).splitlines() if line.strip()),
                str(raw).strip(),
            )
            return EvidenceRef(
                run_id=run.run_id,
                field=field,  # type: ignore[arg-type]
                excerpt=first_line[:240],
            )
    return None


def _collect_evidence_refs(
    runs: list[TestRunDetailItem],
    toolbox: EvidenceToolbox,
) -> list[EvidenceRef]:
    refs: list[EvidenceRef] = []
    seen: set[tuple[str, str]] = set()

    for run in runs:
        if run.status not in ("failed", "error"):
            continue
        details = toolbox.get_run_details(run.run_id)
        if details is None:
            continue
        primary = _first_excerpt(run)
        if primary is not None and (primary.run_id, primary.field) not in seen:
            refs.append(primary)
            seen.add((primary.run_id, primary.field))
        if run.logs and (run.run_id, "logs") not in seen:
            first_log = next(
                (line.strip() for line in run.logs.splitlines() if line.strip()),
                None,
            )
            if first_log:
                refs.append(
                    EvidenceRef(
                        run_id=run.run_id,
                        field="logs",
                        excerpt=first_log[:240],
                    )
                )
                seen.add((run.run_id, "logs"))
        if len(refs) >= 3:
            break

    return refs


class RuleGroundedMockAgent:
    """Offline investigator that uses EvidenceToolbox and deterministic facts.

    Serves as the default engine before an external LLM provider key is configured.
    """

    provider_name = "rule_grounded_mock"

    def investigate(
        self,
        facts: TestFactsSummary,
        runs: list[TestRunDetailItem],
        toolbox: EvidenceToolbox,
    ) -> tuple[InvestigationReport, list[str], str]:
        failing_runs = [r for r in runs if r.status in ("failed", "error")]
        passing_runs = [r for r in runs if r.status == "passed"]

        if failing_runs and passing_runs:
            toolbox.compare_runs(failing_runs[0].run_id, passing_runs[0].run_id)

        for keyword in ("timeout", "lock", "orders", "connection", "500"):
            if toolbox.search_run_logs(keyword):
                break

        evidence_refs = _collect_evidence_refs(runs, toolbox)
        missing = list(facts.missing_signals)
        if not missing:
            missing.append(
                "No server-side application or database transaction logs are attached to confirm internal state."
            )

        if facts.flakiness_label == "insufficient_data":
            hypotheses: list[InvestigationHypothesis] = []
            if failing_runs and evidence_refs:
                hypotheses.append(
                    InvestigationHypothesis(
                        title="Unverified failure from a single or sparse execution",
                        likelihood="low",
                        reasoning=(
                            f"Only {facts.total_runs} run(s) exist ({facts.status_counts.passed} passed, "
                            f"{facts.status_counts.failed + facts.status_counts.error} failed/error). "
                            "A single failure is not enough to classify this test as flaky."
                        ),
                        evidence_refs=evidence_refs,
                    )
                )
            report = InvestigationReport(
                summary=(
                    f"Insufficient execution history for {facts.test_id}: "
                    f"only {facts.status_counts.passed + facts.status_counts.failed + facts.status_counts.error} "
                    "non-skipped run(s) recorded."
                ),
                insufficient_evidence=True,
                hypotheses=hypotheses,
                missing_or_contradictory_evidence=missing,
                suggested_next_check=(
                    f"Re-run {facts.test_id} at least 3–5 times locally (both sequentially and in parallel) "
                    "and upload the batches to establish whether the outcome varies."
                ),
            )
            return report, list(toolbox.calls), self.provider_name

        if facts.flakiness_label == "consistent_pass":
            report = InvestigationReport(
                summary=f"All {facts.status_counts.passed} non-skipped runs of {facts.test_id} passed.",
                insufficient_evidence=False,
                hypotheses=[],
                missing_or_contradictory_evidence=missing,
                suggested_next_check=(
                    "No failure reproduced in recorded runs; monitor under parallel CI runs if flakiness is still suspected."
                ),
            )
            return report, list(toolbox.calls), self.provider_name

        parallel = facts.by_execution_mode.get("parallel")
        sequential = facts.by_execution_mode.get("sequential")
        parallel_only_failures = (
            parallel is not None
            and (parallel.failed + parallel.error) > 0
            and sequential is not None
            and sequential.passed > 0
            and (sequential.failed + sequential.error) == 0
        )

        duration_note = ""
        if (
            facts.duration_stats_ms.passed_median
            and facts.duration_stats_ms.failed_median
        ):
            ratio = (
                facts.duration_stats_ms.failed_median
                / max(1.0, facts.duration_stats_ms.passed_median)
            )
            if ratio >= 2.0:
                duration_note = (
                    f" Failing runs are ~{ratio:.1f}x slower "
                    f"({facts.duration_stats_ms.failed_median:.0f} ms vs {facts.duration_stats_ms.passed_median:.0f} ms)."
                )

        failing_envs = [
            env
            for env, counts in facts.by_environment.items()
            if (counts.failed + counts.error) > 0 and counts.passed == 0
        ]
        passing_envs = [
            env
            for env, counts in facts.by_environment.items()
            if counts.passed > 0 and (counts.failed + counts.error) == 0
        ]
        env_only_failures = bool(failing_envs and passing_envs)

        if parallel_only_failures:
            title = "Shared state or concurrency race under parallel execution"
            likelihood = "high"
            reasoning = (
                f"Failures occur under parallel execution ({parallel.failed + parallel.error} failed) "
                f"while sequential runs pass ({sequential.passed} passed)."
                f"{duration_note}"
            )
            next_check = (
                f"Run `pytest -n 4 {facts.test_id}` with database/request logging enabled "
                "to check whether concurrent workers share state or collide on rows."
            )
        elif env_only_failures:
            title = f"Environment drift or configuration mismatch in {', '.join(failing_envs)}"
            likelihood = "high"
            reasoning = (
                f"All failures occurred in environment(s) {', '.join(failing_envs)} "
                f"while {', '.join(passing_envs)} passed"
                + (" on the same commit." if facts.same_commit_mixed_outcomes else ".")
                + duration_note
            )
            next_check = (
                f"Compare environment variables, secrets, and service dependencies between "
                f"{', '.join(passing_envs)} and {', '.join(failing_envs)} for `{facts.test_id}`."
            )
        elif facts.flakiness_label == "suspected_flaky":
            title = "Intermittent timing, state leakage, or external dependency instability"
            likelihood = "medium"
            reasoning = (
                f"Test produced mixed outcomes ({facts.status_counts.passed} passed, "
                f"{facts.status_counts.failed + facts.status_counts.error} failed/error)"
                + (" on the same commit." if facts.same_commit_mixed_outcomes else " across commits.")
                + duration_note
            )
            next_check = (
                f"Run `{facts.test_id}` 5 times in isolation (`pytest --count=5` or a loop) "
                "and compare logs between passing and failing runs."
            )
        else:
            title = "Consistent deterministic failure across recorded runs"
            likelihood = "high"
            reasoning = (
                f"All {facts.status_counts.failed + facts.status_counts.error} non-skipped runs failed "
                "with no passing runs observed."
            )
            next_check = (
                f"Inspect the primary traceback on `{facts.test_id}` and run it once locally to reproduce."
            )

        summary = (
            f"{facts.test_id} is classified as '{facts.flakiness_label}' "
            f"({facts.status_counts.passed} passed, {facts.status_counts.failed + facts.status_counts.error} failed/error)."
            f"{duration_note}"
        )
        report = InvestigationReport(
            summary=summary,
            insufficient_evidence=False,
            hypotheses=[
                InvestigationHypothesis(
                    title=title,
                    likelihood=likelihood,  # type: ignore[arg-type]
                    reasoning=reasoning,
                    evidence_refs=evidence_refs,
                )
            ],
            missing_or_contradictory_evidence=missing,
            suggested_next_check=next_check,
        )
        return report, list(toolbox.calls), self.provider_name


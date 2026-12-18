"""Read-only evidence tools scoped to a single (repository, test_id)."""

from typing import Any

from backend.app.schemas import TestRunDetailItem


class EvidenceToolbox:
    """Provides bounded, read-only access to one test's stored run history."""

    def __init__(self, runs: list[TestRunDetailItem]) -> None:
        self._runs = runs
        self._by_id = {run.run_id: run for run in runs}
        self.calls: list[str] = []

    def get_run_details(self, run_id: str) -> dict[str, Any] | None:
        """Return full metadata, error, trace, and logs for one run of this test."""
        self.calls.append(f"get_run_details({run_id})")
        run = self._by_id.get(run_id)
        if run is None:
            return None
        return run.model_dump(mode="json")

    def search_run_logs(self, query: str) -> list[dict[str, str]]:
        """Search error_message, stack_trace, and logs case-insensitively."""
        self.calls.append(f"search_run_logs({query})")
        needle = query.strip().lower()
        if not needle:
            return []

        matches: list[dict[str, str]] = []
        for run in self._runs:
            for field in ("error_message", "stack_trace", "logs"):
                text = getattr(run, field)
                if not text:
                    continue
                for line in text.splitlines():
                    if needle in line.lower():
                        matches.append(
                            {
                                "run_id": run.run_id,
                                "field": field,
                                "excerpt": line.strip()[:300],
                            }
                        )
                        break
        return matches

    def compare_runs(self, run_a_id: str, run_b_id: str) -> dict[str, Any] | None:
        """Return a side-by-side summary comparing two runs of this test."""
        self.calls.append(f"compare_runs({run_a_id}, {run_b_id})")
        run_a = self._by_id.get(run_a_id)
        run_b = self._by_id.get(run_b_id)
        if run_a is None or run_b is None:
            return None

        changed_fields: list[str] = []
        for attr in ("commit_sha", "environment", "execution_mode", "status"):
            if getattr(run_a, attr) != getattr(run_b, attr):
                changed_fields.append(attr)

        return {
            "run_a": {
                "run_id": run_a.run_id,
                "status": run_a.status,
                "duration_ms": run_a.duration_ms,
                "commit_sha": run_a.commit_sha,
                "environment": run_a.environment,
                "execution_mode": run_a.execution_mode,
                "error_message": run_a.error_message,
            },
            "run_b": {
                "run_id": run_b.run_id,
                "status": run_b.status,
                "duration_ms": run_b.duration_ms,
                "commit_sha": run_b.commit_sha,
                "environment": run_b.environment,
                "execution_mode": run_b.execution_mode,
                "error_message": run_b.error_message,
            },
            "changed_fields": changed_fields,
            "duration_diff_ms": run_a.duration_ms - run_b.duration_ms,
        }


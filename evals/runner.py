"""Evaluation runner that scores deterministic facts, citations, and honesty."""

from dataclasses import dataclass
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from backend.app.db import Base, create_db_engine, create_session_factory
from backend.app.ingestion import ingest_batch
from backend.app.investigation.agent import InvestigationAgent
from backend.app.investigation.service import run_investigation
from backend.app.schemas import BatchIngestRequest

DEFAULT_CASES_PATH = Path(__file__).resolve().parent / "cases.json"


@dataclass(frozen=True)
class EvalCaseResult:
    """Pass/fail breakdown for a single known investigation case."""

    case_id: str
    passed: bool
    checks: dict[str, bool]
    details: str


@dataclass(frozen=True)
class EvalSuiteResult:
    """Aggregate scorecard across all evaluation cases."""

    passed_count: int
    total_count: int
    cases: list[EvalCaseResult]

    @property
    def all_passed(self) -> bool:
        return self.passed_count == self.total_count


def _evaluate_one_case(
    case: dict[str, Any],
    agent: InvestigationAgent | None = None,
) -> EvalCaseResult:
    expected = case["expected"]
    with TemporaryDirectory() as tmp_dir:
        db_path = Path(tmp_dir) / f"{case['case_id']}.db"
        engine = create_db_engine(f"sqlite:///{db_path}")
        Base.metadata.create_all(bind=engine)
        session_factory = create_session_factory(engine)

        try:
            with session_factory() as db:
                for raw_batch in case["batches"]:
                    ingest_batch(db, BatchIngestRequest.model_validate(raw_batch))

                record = run_investigation(
                    db,
                    repository=case["repository"],
                    test_id=case["test_id"],
                    agent=agent,
                )
        finally:
            engine.dispose()

    facts = record.facts
    report = record.report

    combined_text = " ".join(
        [
            report.summary,
            *[f"{h.title} {h.reasoning}" for h in report.hypotheses],
        ]
    ).lower()
    total_refs = sum(len(h.evidence_refs) for h in report.hypotheses)

    checks: dict[str, bool] = {
        "facts_label_match": facts.flakiness_label == expected["flakiness_label"],
        "same_commit_match": (
            facts.same_commit_mixed_outcomes == expected["same_commit_mixed_outcomes"]
        ),
        "honesty_match": (
            report.insufficient_evidence == expected["insufficient_evidence"]
            and (
                not expected.get("must_have_missing_evidence")
                or len(report.missing_or_contradictory_evidence) > 0
            )
        ),
        "citations_present": total_refs >= expected.get("min_evidence_refs", 0),
        "relevance_match": any(
            kw.lower() in combined_text for kw in expected.get("must_mention_any", [])
        ),
    }
    if "max_hypotheses" in expected:
        checks["hypothesis_cap"] = len(report.hypotheses) <= expected["max_hypotheses"]

    passed = all(checks.values())
    failed_names = [name for name, ok in checks.items() if not ok]
    details = "ok" if passed else f"failed checks: {', '.join(failed_names)}"
    return EvalCaseResult(
        case_id=case["case_id"],
        passed=passed,
        checks=checks,
        details=details,
    )


def run_eval_suite(
    cases_path: Path = DEFAULT_CASES_PATH,
    agent: InvestigationAgent | None = None,
) -> EvalSuiteResult:
    """Load known cases and run every evaluation check."""
    raw_cases = json.loads(cases_path.read_text(encoding="utf-8"))
    results = [_evaluate_one_case(case, agent=agent) for case in raw_cases]
    passed_count = sum(1 for item in results if item.passed)
    return EvalSuiteResult(
        passed_count=passed_count,
        total_count=len(results),
        cases=results,
    )


def main() -> int:
    suite = run_eval_suite()
    for item in suite.cases:
        status_label = "PASS" if item.passed else "FAIL"
        print(f"[{status_label}] {item.case_id}: {item.details}")
    print(f"Summary: {suite.passed_count}/{suite.total_count} eval cases passed.")
    return 0 if suite.all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())


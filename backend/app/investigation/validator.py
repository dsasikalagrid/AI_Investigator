"""Strict validation of AI-generated InvestigationReports before saving or display."""

import re

from backend.app.schemas import (
    InvestigationReport,
    TestFactsSummary,
    TestRunDetailItem,
)


class InvestigationValidationError(Exception):
    """Raised when an AI report cites missing runs, fabricated excerpts, or violates honesty rules."""


def _normalize_whitespace(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().lower()


def validate_investigation_report(
    report: InvestigationReport,
    facts: TestFactsSummary,
    runs: list[TestRunDetailItem],
) -> InvestigationReport:
    """Verify every evidence reference exists on this test and enforce uncertainty guardrails."""
    runs_by_id = {run.run_id: run for run in runs}

    if facts.flakiness_label == "insufficient_data":
        if not report.insufficient_evidence:
            raise InvestigationValidationError(
                "insufficient_evidence must be true when flakiness_label is 'insufficient_data'."
            )
        if not report.missing_or_contradictory_evidence:
            raise InvestigationValidationError(
                "missing_or_contradictory_evidence must not be empty when data is insufficient."
            )

    for hypothesis in report.hypotheses:
        for ref in hypothesis.evidence_refs:
            run = runs_by_id.get(ref.run_id)
            if run is None:
                raise InvestigationValidationError(
                    f"Evidence reference cites unknown run_id '{ref.run_id}' for test '{facts.test_id}'."
                )

            field_value = getattr(run, ref.field)
            if not field_value or not str(field_value).strip():
                raise InvestigationValidationError(
                    f"Evidence reference cites empty field '{ref.field}' on run '{ref.run_id}'."
                )

            if ref.excerpt:
                norm_field = _normalize_whitespace(str(field_value))
                norm_excerpt = _normalize_whitespace(ref.excerpt)
                if norm_excerpt not in norm_field:
                    raise InvestigationValidationError(
                        f"Evidence excerpt '{ref.excerpt}' was not found in '{ref.field}' of run '{ref.run_id}'."
                    )

    return report


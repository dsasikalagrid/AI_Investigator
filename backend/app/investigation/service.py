"""Service orchestration for creating, listing, and reviewing investigations."""

from datetime import datetime, timezone
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.analysis import analyze_test_runs
from backend.app.investigation.agent import InvestigationAgent, RuleGroundedMockAgent
from backend.app.investigation.tools import EvidenceToolbox
from backend.app.investigation.validator import validate_investigation_report
from backend.app.models import Investigation
from backend.app.queries import get_test_runs
from backend.app.schemas import (
    InvestigationFeedback,
    InvestigationFeedbackRequest,
    InvestigationRecord,
    InvestigationReport,
    TestFactsSummary,
)


class InvestigationNotFoundError(Exception):
    """Raised when an investigation ID does not exist."""

    def __init__(self, investigation_id: str) -> None:
        self.investigation_id = investigation_id
        super().__init__(f"Investigation '{investigation_id}' was not found.")


def _row_to_record(row: Investigation) -> InvestigationRecord:
    return InvestigationRecord(
        investigation_id=row.id,
        repository=row.repository,
        test_id=row.test_id,
        provider=row.provider,
        tools_used=json.loads(row.tools_used_json),
        created_at=row.created_at,
        facts=TestFactsSummary.model_validate_json(row.facts_json),
        report=InvestigationReport.model_validate_json(row.report_json),
        feedback=InvestigationFeedback(
            status=row.feedback_status,  # type: ignore[arg-type]
            note=row.feedback_note,
            updated_at=row.feedback_updated_at,
        ),
    )


def run_investigation(
    db: Session,
    *,
    repository: str,
    test_id: str,
    agent: InvestigationAgent | None = None,
) -> InvestigationRecord:
    """Compute facts, run the investigator agent, validate citations, and persist."""
    runs = get_test_runs(db, repository=repository, test_id=test_id)
    facts = analyze_test_runs(repository=repository, test_id=test_id, runs=runs)
    toolbox = EvidenceToolbox(runs)
    resolved_agent = agent or RuleGroundedMockAgent()

    report, tools_used, provider = resolved_agent.investigate(facts, runs, toolbox)
    validated_report = validate_investigation_report(report, facts, runs)

    row = Investigation(
        repository=repository,
        test_id=test_id,
        provider=provider,
        tools_used_json=json.dumps(tools_used),
        facts_json=facts.model_dump_json(),
        report_json=validated_report.model_dump_json(),
        feedback_status="unresolved",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _row_to_record(row)


def list_investigations(
    db: Session, *, repository: str, test_id: str
) -> list[InvestigationRecord]:
    """Return past investigations for one (repository, test_id), newest first."""
    stmt = (
        select(Investigation)
        .where(
            Investigation.repository == repository,
            Investigation.test_id == test_id,
        )
        .order_by(Investigation.created_at.desc())
    )
    rows = db.execute(stmt).scalars().all()
    return [_row_to_record(row) for row in rows]


def update_investigation_feedback(
    db: Session,
    *,
    investigation_id: str,
    payload: InvestigationFeedbackRequest,
) -> InvestigationRecord:
    """Record confirmed/rejected/unresolved developer feedback on an investigation."""
    row = db.get(Investigation, investigation_id)
    if row is None:
        raise InvestigationNotFoundError(investigation_id)

    row.feedback_status = payload.status
    row.feedback_note = payload.note.strip() if payload.note else None
    row.feedback_updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return _row_to_record(row)


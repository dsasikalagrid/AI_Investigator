"""HTTP routes for triggering, reading, and reviewing AI investigations."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.investigation.service import (
    list_investigations,
    run_investigation,
    update_investigation_feedback,
)
from backend.app.schemas import (
    InvestigationCreateRequest,
    InvestigationFeedbackRequest,
    InvestigationListResponse,
    InvestigationRecord,
)

router = APIRouter(prefix="/api/v1/investigations", tags=["investigations"])


@router.post(
    "",
    response_model=InvestigationRecord,
    status_code=status.HTTP_201_CREATED,
)
def create_investigation(
    payload: InvestigationCreateRequest,
    db: Session = Depends(get_db),
) -> InvestigationRecord:
    """Run an AI investigation for one test and store the validated report."""
    return run_investigation(
        db,
        repository=payload.repository,
        test_id=payload.test_id,
    )


@router.get("", response_model=InvestigationListResponse)
def read_investigations(
    repository: str = Query(min_length=1, max_length=128),
    test_id: str = Query(min_length=1, max_length=512),
    db: Session = Depends(get_db),
) -> InvestigationListResponse:
    """List saved investigations for one (repository, test_id)."""
    items = list_investigations(db, repository=repository, test_id=test_id)
    return InvestigationListResponse(investigations=items)


@router.patch("/{investigation_id}/feedback", response_model=InvestigationRecord)
def save_feedback(
    investigation_id: str,
    payload: InvestigationFeedbackRequest,
    db: Session = Depends(get_db),
) -> InvestigationRecord:
    """Record confirmed, rejected, or unresolved feedback on an investigation."""
    return update_investigation_feedback(
        db,
        investigation_id=investigation_id,
        payload=payload,
    )


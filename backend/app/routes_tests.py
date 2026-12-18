"""HTTP routes for querying stored tests and their run histories."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.analysis import get_test_facts
from backend.app.db import get_db
from backend.app.queries import get_test_runs, list_tests
from backend.app.schemas import (
    TestFactsSummary,
    TestListResponse,
    TestRunHistoryResponse,
)

router = APIRouter(prefix="/api/v1/tests", tags=["tests"])


@router.get("", response_model=TestListResponse)
def read_tests(
    repository: str | None = Query(default=None, min_length=1, max_length=128),
    db: Session = Depends(get_db),
) -> TestListResponse:
    """List tracked tests grouped by (repository, test_id)."""
    return TestListResponse(tests=list_tests(db, repository=repository))


@router.get("/runs", response_model=TestRunHistoryResponse)
def read_test_runs(
    repository: str = Query(min_length=1, max_length=128),
    test_id: str = Query(min_length=1, max_length=512),
    db: Session = Depends(get_db),
) -> TestRunHistoryResponse:
    """Return all recorded runs and batch metadata for one test."""
    runs = get_test_runs(db, repository=repository, test_id=test_id)
    return TestRunHistoryResponse(repository=repository, test_id=test_id, runs=runs)


@router.get("/facts", response_model=TestFactsSummary)
def read_test_facts(
    repository: str = Query(min_length=1, max_length=128),
    test_id: str = Query(min_length=1, max_length=512),
    db: Session = Depends(get_db),
) -> TestFactsSummary:
    """Return deterministic pattern analysis facts for one test."""
    return get_test_facts(db, repository=repository, test_id=test_id)


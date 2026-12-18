"""HTTP routes for ingesting test-run batches."""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from backend.app.db import get_db
from backend.app.ingestion import ingest_batch
from backend.app.schemas import BatchIngestRequest, BatchIngestResponse

router = APIRouter(prefix="/api/v1/test-runs", tags=["test-runs"])


@router.post(
    "/batches",
    response_model=BatchIngestResponse,
    status_code=status.HTTP_201_CREATED,
)
def upload_batch(
    payload: BatchIngestRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> BatchIngestResponse:
    """Ingest a batch of test results idempotently."""
    result = ingest_batch(db, payload)
    response.status_code = (
        status.HTTP_200_OK if result.is_duplicate else status.HTTP_201_CREATED
    )
    return BatchIngestResponse(
        status="duplicate" if result.is_duplicate else "created",
        batch_id=result.batch_id,
        repository=result.repository,
        suite_run_id=result.suite_run_id,
        inserted_count=result.inserted_count,
        duplicate_count=result.duplicate_count,
    )


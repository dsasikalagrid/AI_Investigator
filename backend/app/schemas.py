"""Pydantic schemas for the HTTP test-run batch ingestion contract."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


TestStatus = Literal["passed", "failed", "skipped", "error"]
ExecutionMode = Literal["sequential", "parallel", "unknown"]
FlakinessClassification = Literal[
    "insufficient_data",
    "consistent_pass",
    "consistent_fail",
    "suspected_flaky",
]


def _require_non_blank(value: str, field_name: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{field_name} must not be empty or whitespace")
    return stripped


def _require_timezone(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must include a timezone (e.g. 'Z' or '+00:00')")
    return value


class TestExecutionInput(BaseModel):
    """One test execution entry inside an uploaded suite batch."""

    __test__ = False

    test_id: str = Field(min_length=1, max_length=512)
    status: TestStatus
    duration_ms: int = Field(ge=0)
    attempt: int = Field(default=1, ge=1)
    error_message: str | None = Field(default=None, max_length=4096)
    stack_trace: str | None = Field(default=None, max_length=65536)
    logs: str | None = Field(default=None, max_length=65536)
    truncated: bool = False

    @field_validator("test_id")
    @classmethod
    def validate_test_id(cls, value: str) -> str:
        return _require_non_blank(value, "test_id")


class BatchIngestRequest(BaseModel):
    """Request body for POST /api/v1/test-runs/batches (schema_version='1')."""

    schema_version: str
    repository: str = Field(min_length=1, max_length=128)
    suite_run_id: str = Field(min_length=1, max_length=128)
    commit_sha: str = Field(min_length=1, max_length=64)
    branch: str | None = Field(default=None, max_length=128)
    environment: str = Field(min_length=1, max_length=64)
    execution_mode: ExecutionMode
    runner_args: str | None = Field(default=None, max_length=512)
    started_at: datetime
    finished_at: datetime | None = None
    tests: list[TestExecutionInput] = Field(min_length=1, max_length=5000)

    @field_validator("schema_version")
    @classmethod
    def validate_schema_version(cls, value: str) -> str:
        if value != "1":
            raise ValueError(f"Unsupported schema_version '{value}'. Expected '1'.")
        return value

    @field_validator("repository", "suite_run_id", "commit_sha", "environment")
    @classmethod
    def validate_required_strings(cls, value: str, info: Any) -> str:
        return _require_non_blank(value, info.field_name)

    @field_validator("started_at")
    @classmethod
    def validate_started_at(cls, value: datetime) -> datetime:
        return _require_timezone(value, "started_at")

    @field_validator("finished_at")
    @classmethod
    def validate_finished_at(cls, value: datetime | None) -> datetime | None:
        if value is not None:
            return _require_timezone(value, "finished_at")
        return None

    @model_validator(mode="after")
    def validate_batch_invariants(self) -> "BatchIngestRequest":
        if self.finished_at is not None and self.finished_at < self.started_at:
            raise ValueError("finished_at must not be earlier than started_at")

        seen_keys: set[tuple[str, int]] = set()
        for item in self.tests:
            key = (item.test_id, item.attempt)
            if key in seen_keys:
                raise ValueError(
                    f"Duplicate test execution in batch for test_id='{item.test_id}' "
                    f"and attempt={item.attempt}"
                )
            seen_keys.add(key)

        return self


class BatchIngestResponse(BaseModel):
    """Response body returned after creating or deduplicating a batch."""

    status: Literal["created", "duplicate"]
    batch_id: str
    repository: str
    suite_run_id: str
    inserted_count: int
    duplicate_count: int


class TestSummaryItem(BaseModel):
    """Aggregated history summary for one (repository, test_id)."""

    __test__ = False

    repository: str
    test_id: str
    total_runs: int
    passed_count: int
    failed_count: int
    error_count: int
    skipped_count: int
    classification: FlakinessClassification
    last_status: TestStatus
    last_run_at: datetime


class TestListResponse(BaseModel):
    """Response body for GET /api/v1/tests."""

    __test__ = False

    tests: list[TestSummaryItem]


class TestRunDetailItem(BaseModel):
    """One test execution joined with its parent SuiteBatch context."""

    __test__ = False

    run_id: str
    batch_id: str
    suite_run_id: str
    commit_sha: str
    branch: str | None
    environment: str
    execution_mode: ExecutionMode
    started_at: datetime
    attempt: int
    status: TestStatus
    duration_ms: int
    error_message: str | None
    stack_trace: str | None
    logs: str | None
    truncated: bool


class TestRunHistoryResponse(BaseModel):
    """Response body for GET /api/v1/tests/runs."""

    __test__ = False

    repository: str
    test_id: str
    runs: list[TestRunDetailItem]


class OutcomeCounts(BaseModel):
    """Counts of test outcomes within a slice or overall."""

    passed: int = 0
    failed: int = 0
    error: int = 0
    skipped: int = 0


class DurationStatsMs(BaseModel):
    """Duration summary in milliseconds comparing passing and failing runs."""

    passed_median: float | None
    failed_median: float | None
    min: int | None
    max: int | None


class CommitOutcomeSummary(OutcomeCounts):
    """Outcome counts for one commit_sha."""

    commit_sha: str


class ErrorCluster(BaseModel):
    """Failing/error runs grouped by identical error message."""

    error_message: str
    count: int
    run_ids: list[str]


EvidenceField = Literal["error_message", "stack_trace", "logs"]
HypothesisLikelihood = Literal["high", "medium", "low"]
FeedbackStatus = Literal["confirmed", "rejected", "unresolved"]


class TestFactsSummary(BaseModel):
    """Deterministic facts calculated in Python for one (repository, test_id)."""

    __test__ = False

    repository: str
    test_id: str
    total_runs: int
    status_counts: OutcomeCounts
    failure_rate: float | None
    flakiness_label: FlakinessClassification
    duration_stats_ms: DurationStatsMs
    by_environment: dict[str, OutcomeCounts]
    by_execution_mode: dict[str, OutcomeCounts]
    by_commit: list[CommitOutcomeSummary]
    same_commit_mixed_outcomes: bool
    error_clusters: list[ErrorCluster]
    missing_signals: list[str]


class EvidenceRef(BaseModel):
    """Verified citation linking a claim to an exact stored run and text excerpt."""

    run_id: str = Field(min_length=1)
    field: EvidenceField
    excerpt: str | None = Field(default=None, max_length=1000)


class InvestigationHypothesis(BaseModel):
    """One ranked root-cause hypothesis supported by verified evidence references."""

    title: str = Field(min_length=1, max_length=200)
    likelihood: HypothesisLikelihood
    reasoning: str = Field(min_length=1, max_length=2000)
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)


class InvestigationReport(BaseModel):
    """Structured AI diagnosis returned after strict citation validation."""

    summary: str = Field(min_length=1, max_length=2000)
    insufficient_evidence: bool
    hypotheses: list[InvestigationHypothesis] = Field(default_factory=list)
    missing_or_contradictory_evidence: list[str] = Field(default_factory=list)
    suggested_next_check: str = Field(min_length=1, max_length=1500)


class InvestigationCreateRequest(BaseModel):
    """Request body for POST /api/v1/investigations."""

    repository: str = Field(min_length=1, max_length=128)
    test_id: str = Field(min_length=1, max_length=512)

    @field_validator("repository", "test_id")
    @classmethod
    def validate_non_blank(cls, value: str, info: Any) -> str:
        return _require_non_blank(value, info.field_name)


class InvestigationFeedbackRequest(BaseModel):
    """Request body for PATCH /api/v1/investigations/{id}/feedback."""

    status: FeedbackStatus
    note: str | None = Field(default=None, max_length=2000)


class InvestigationFeedback(BaseModel):
    """Current developer feedback recorded on an investigation."""

    status: FeedbackStatus
    note: str | None = None
    updated_at: datetime | None = None


class InvestigationRecord(BaseModel):
    """Full stored investigation returned to the UI."""

    investigation_id: str
    repository: str
    test_id: str
    provider: str
    tools_used: list[str]
    created_at: datetime
    facts: TestFactsSummary
    report: InvestigationReport
    feedback: InvestigationFeedback


class InvestigationListResponse(BaseModel):
    """Response body for GET /api/v1/investigations."""

    investigations: list[InvestigationRecord]


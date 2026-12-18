"""SQLAlchemy ORM models for suite batches and individual test executions."""

from datetime import datetime, timezone
import uuid

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db import Base


def _new_uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SuiteBatch(Base):
    """Represents one execution of a repository's test suite."""

    __tablename__ = "suite_batches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    repository: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    suite_run_id: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    commit_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    branch: Mapped[str | None] = mapped_column(String(128), nullable=True)
    environment: Mapped[str] = mapped_column(String(64), nullable=False)
    execution_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    runner_args: Mapped[str | None] = mapped_column(String(512), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    runs: Mapped[list["TestRun"]] = relationship(
        back_populates="batch",
        cascade="all, delete-orphan",
    )


class TestRun(Base):
    """Represents one execution of a single test inside a SuiteBatch."""

    __test__ = False  # Prevent pytest from treating this ORM model as a test class.
    __tablename__ = "test_runs"
    __table_args__ = (
        UniqueConstraint(
            "batch_id",
            "test_id",
            "attempt",
            name="uq_test_run_batch_test_attempt",
        ),
        Index("ix_test_runs_repo_test_id", "repository", "test_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    batch_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("suite_batches.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    repository: Mapped[str] = mapped_column(String(128), nullable=False)
    test_id: Mapped[str] = mapped_column(String(512), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    stack_trace: Mapped[str | None] = mapped_column(Text, nullable=True)
    logs: Mapped[str | None] = mapped_column(Text, nullable=True)
    truncated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    batch: Mapped["SuiteBatch"] = relationship(back_populates="runs")


class Investigation(Base):
    """Persisted AI investigation report, snapshot facts, and developer feedback."""

    __tablename__ = "investigations"
    __table_args__ = (
        Index("ix_investigations_repo_test_id", "repository", "test_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    repository: Mapped[str] = mapped_column(String(128), nullable=False)
    test_id: Mapped[str] = mapped_column(String(512), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    tools_used_json: Mapped[str] = mapped_column(Text, nullable=False)
    facts_json: Mapped[str] = mapped_column(Text, nullable=False)
    report_json: Mapped[str] = mapped_column(Text, nullable=False)
    feedback_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unresolved"
    )
    feedback_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    feedback_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

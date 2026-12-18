"""Shared pytest fixtures for backend unit and API tests."""

from collections.abc import Iterator
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from backend.app.config import Settings
from backend.app.db import Base
from backend.app.main import create_app


@pytest.fixture()
def app(tmp_path: Path) -> Iterator[FastAPI]:
    """Create a FastAPI app wired to an isolated temporary SQLite database."""
    db_file = tmp_path / "test_investigator.db"
    settings = Settings(database_url=f"sqlite:///{db_file}")
    test_app = create_app(settings)
    Base.metadata.create_all(bind=test_app.state.engine)
    yield test_app
    test_app.state.engine.dispose()


@pytest.fixture()
def client(app: FastAPI) -> Iterator[TestClient]:
    """Return an HTTP test client bound to the isolated app."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def db_session(app: FastAPI) -> Iterator[Session]:
    """Open a database session directly for model and constraint tests."""
    session_factory = app.state.session_factory
    with session_factory() as session:
        yield session


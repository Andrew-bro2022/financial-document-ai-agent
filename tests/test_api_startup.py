from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from psycopg import OperationalError, sql

from financial_agent import api
from financial_agent.storage import migrate
from financial_agent.workflow import DEMO_QUESTION


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (ValueError, "Database connection is not configured."),
        (OperationalError, "Cannot connect to PostgreSQL."),
    ],
)
def test_api_reports_database_startup_failures(monkeypatch, failure, message):
    def fail_connection():
        raise failure("private connection details")

    monkeypatch.setattr(api, "connect", fail_connection)
    client = TestClient(api.app)

    catalog = client.get("/documents")
    answer = client.post("/ask", json={"question": DEMO_QUESTION})
    assert catalog.status_code == answer.status_code == 503
    assert catalog.json() == answer.json()
    assert catalog.json()["detail"].startswith(message)
    assert "private connection details" not in catalog.text


def test_catalog_distinguishes_missing_tables_from_empty_corpora(db, monkeypatch):
    schema = db.execute("SELECT current_schema() AS name").fetchone()["name"]
    db.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))

    @contextmanager
    def open_test_db():
        yield db

    monkeypatch.setattr(api, "api_connection", open_test_db)
    client = TestClient(api.app)

    uninitialized = client.get("/documents")
    assert uninitialized.status_code == 503
    assert uninitialized.json()["detail"].startswith("Report storage is not initialized.")

    migrate(db, vectors=False)
    for corpus in ("demo", "official"):
        empty = client.get("/documents", params={"corpus": corpus})
        assert empty.status_code == 200
        assert empty.json() == []

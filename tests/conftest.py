import os
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql

from financial_agent.models import load_sources
from financial_agent.storage import connect, import_report, migrate
from fixtures.generate import generate


@pytest.fixture
def demo_reports(tmp_path):
    reports = []
    for source in load_sources():
        path = tmp_path / source.file
        generate(source, path)
        reports.append((source, path.read_bytes()))
    return reports


@pytest.fixture
def db():
    dsn = os.environ.get("FINANCIAL_AGENT_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set FINANCIAL_AGENT_TEST_DATABASE_URL to run PostgreSQL integration tests")
    schema = sql.Identifier(f"test_{uuid4().hex}")
    with connect(dsn) as conn:
        conn.autocommit = True
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        conn.execute(sql.SQL("SET search_path TO {}, public").format(schema))
        try:
            yield conn
        finally:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))


@pytest.fixture
def seeded_db(db, demo_reports):
    migrate(db)
    for source, pdf in demo_reports:
        import_report(db, source, pdf)
    return db


@pytest.fixture
def database_error():
    return psycopg.DatabaseError

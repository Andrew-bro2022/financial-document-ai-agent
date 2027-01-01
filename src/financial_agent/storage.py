"""PostgreSQL storage for immutable report versions and their active pointers."""

from contextlib import contextmanager
from dataclasses import asdict
from os import environ

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .ingest import parse_report, validate_report
from .models import ROOT, Source
from .official import parse_official


def database_url() -> str:
    load_dotenv(ROOT / ".env")
    dsn = environ.get("FINANCIAL_AGENT_DATABASE_URL")
    if not dsn:
        raise ValueError("Set FINANCIAL_AGENT_DATABASE_URL or copy .env.example to .env")
    return dsn


def connect(dsn: str | None = None):
    return psycopg.connect(
        dsn or database_url(), row_factory=dict_row, connect_timeout=5, prepare_threshold=None
    )


def migrate(conn, *, vectors: bool = True) -> None:
    """Apply numbered SQL migrations atomically; callers own the connection."""
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(302515301)")
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY)")
        applied = {row["name"] for row in conn.execute("SELECT name FROM schema_migrations")}
        for migration in sorted((ROOT / "db/migrations").glob("*.sql")):
            if not vectors and migration.name == "002_vectors.sql":
                continue
            if migration.name not in applied:
                conn.execute(migration.read_text(encoding="utf-8"), prepare=False)
                conn.execute("INSERT INTO schema_migrations VALUES (%s)", (migration.name,))


def import_report(conn, source: Source, pdf: bytes) -> tuple[bool, bool]:
    """Return (version_created, pointer_changed) after validation and activation."""
    parsed = (
        parse_official(source, pdf) if source.corpus == "official" else parse_report(source, pdf)
    )
    validate_report(parsed)
    doc = parsed.document
    with conn.transaction():
        conn.execute(
            "INSERT INTO sources (id, corpus, source_url) VALUES (%s, %s, %s) "
            "ON CONFLICT DO NOTHING",
            (source.id, source.corpus, source.url),
        )
        active = conn.execute(
            "SELECT active_document_id, corpus, source_url FROM sources WHERE id = %s FOR UPDATE",
            (source.id,),
        ).fetchone()
        if (active["corpus"], active["source_url"]) != (source.corpus, source.url):
            raise ValueError("The source ID is already registered with different provenance.")
        if active["active_document_id"] == doc.id:
            return False, False

        inserted = (
            conn.execute(
                """
            INSERT INTO documents (
                id, source_id, institution, period, quarter_end, report_date, title, file_name,
                sha256, parser_version, page_count, scan_pages, pdf
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
                (
                    doc.id,
                    source.id,
                    source.institution,
                    source.period,
                    source.quarter_end,
                    source.report_date,
                    source.title,
                    source.file,
                    doc.sha256,
                    doc.parser_version,
                    doc.page_count,
                    list(doc.scan_pages),
                    parsed.pdf,
                ),
            ).rowcount
            == 1
        )
        if inserted:
            with conn.cursor() as cursor:
                cursor.executemany(
                    """
                    INSERT INTO evidence (
                        id, document_id, page, printed_page, kind, metric, basis, body, location
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    [
                        (
                            item.id,
                            doc.id,
                            item.page,
                            item.printed_page,
                            item.kind,
                            item.metric,
                            item.basis,
                            item.text,
                            Jsonb(
                                {
                                    key: value
                                    for key, value in asdict(item).items()
                                    if key
                                    in {
                                        "bbox",
                                        "row_bbox",
                                        "header_bbox",
                                        "header_page",
                                        "row_label",
                                        "column_label",
                                        "currency",
                                        "unit",
                                        "raw_value",
                                        "printed_bbox",
                                        "fact_period",
                                    }
                                    and value is not None
                                }
                            ),
                        )
                        for item in parsed.evidence
                    ],
                )
                cursor.executemany(
                    """
                    INSERT INTO facts (
                        id, document_id, evidence_id, metric, basis, scope, period, period_window,
                        amount, restated
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    [
                        (
                            fact.id,
                            doc.id,
                            fact.evidence_id,
                            fact.metric,
                            fact.basis,
                            fact.scope,
                            fact.period,
                            fact.window,
                            fact.value,
                            fact.restated,
                        )
                        for fact in parsed.facts
                    ],
                )
        conn.execute(
            "UPDATE sources SET active_document_id = %s WHERE id = %s", (doc.id, source.id)
        )
        return inserted, True


@contextmanager
def read_snapshot(conn, *, readonly: bool = True):
    """Keep retrieval, calculation inputs, and citation checks on one active version."""
    with conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        if readonly:
            conn.execute("SET TRANSACTION READ ONLY")
        yield

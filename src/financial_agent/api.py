"""Loopback API for the evidence explorer."""

from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from psycopg import Error as DatabaseError
from psycopg.errors import UndefinedTable
from pydantic import BaseModel, ConfigDict, StringConstraints

from .embeddings import MiniLM, ModelUnavailable
from .generation import ExtractiveModel
from .retrieval import active_evidence
from .storage import connect, migrate, read_snapshot
from .workflow import CitationError, _pdf_bytes, answer_question, verify_citations

app = FastAPI(title="Financial Document AI Agent", version="0.2.0")
Corpus = Literal["demo", "official"]
QuestionText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)
]


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: QuestionText
    corpus: Corpus = "demo"
    mode: Literal["keyword", "vector", "hybrid"] = "keyword"
    generation: Literal["template", "model"] = "template"


def api_connection():
    try:
        conn = connect()
    except ValueError as exc:
        raise HTTPException(
            503,
            "Database connection is not configured. Check FINANCIAL_AGENT_DATABASE_URL in .env.",
        ) from exc
    except DatabaseError as exc:
        raise HTTPException(
            503,
            "Cannot connect to PostgreSQL. Start the database and check the connection settings.",
        ) from exc
    conn.autocommit = True
    return conn


@lru_cache(maxsize=1)
def cached_model():
    return MiniLM()


@app.get("/documents")
def documents(corpus: Corpus = "demo"):
    try:
        with api_connection() as conn:
            rows = conn.execute(
                """
                SELECT d.id, d.source_id, d.institution, d.title, d.period, d.quarter_end,
                       d.report_date, d.page_count, s.corpus, s.source_url
                FROM documents d JOIN sources s ON s.active_document_id = d.id
                WHERE s.corpus = %s ORDER BY d.quarter_end DESC, d.institution
                """,
                (corpus,),
            ).fetchall()
            return [row | {"pdf_url": document_url(row["id"], row["source_url"])} for row in rows]
    except UndefinedTable as exc:
        raise HTTPException(
            503, "Report storage is not initialized. Follow the import steps to create its tables."
        ) from exc
    except DatabaseError as exc:
        raise HTTPException(
            503, "Could not list reports. Check the local database and API logs."
        ) from exc


@app.post("/ask")
def ask(payload: Question):
    mode, model, reason = payload.mode, None, None
    if mode != "keyword":
        try:
            model = cached_model()
        except ModelUnavailable as exc:
            mode, reason = "keyword", str(exc)
    generator = ExtractiveModel.configured() if payload.generation == "model" else None
    if payload.generation == "model" and generator is None:
        raise HTTPException(503, "Configure a model endpoint and model ID to use model generation.")
    try:
        with api_connection() as conn:
            if model is not None:
                migrate(conn)
            result = answer_question(
                conn,
                payload.question,
                mode,
                model,
                mode_reason=reason,
                corpus=payload.corpus,
                generator=generator,
            )
    except (ValueError, DatabaseError) as exc:
        raise HTTPException(
            503, "Database unavailable. Configure the connection and ingest PDFs."
        ) from exc
    for item in result["evidence"]:
        item["pdf_url"] = evidence_url(item)
    return result


def document_url(document_id: UUID, source_url: str | None) -> str:
    return source_url or f"/documents/{document_id}/pdf"


def evidence_url(item: dict) -> str:
    url = document_url(item["document_id"], item["source_url"])
    return f"{url}#page={item['page']}"


@app.get("/evidence/{evidence_id}")
def evidence(evidence_id: UUID, corpus: Corpus = "demo"):
    try:
        with api_connection() as conn, read_snapshot(conn):
            rows = active_evidence(conn, [evidence_id], corpus)
            if not rows:
                raise HTTPException(404, "Evidence is unavailable in this active corpus.")
            item = verify_citations(conn, {evidence_id: rows[0]}, corpus)[0]
    except CitationError as exc:
        raise HTTPException(409, str(exc)) from exc
    except (ValueError, DatabaseError) as exc:
        raise HTTPException(503, "Evidence database unavailable.") from exc
    return item | {"pdf_url": evidence_url(item)}


@app.get("/documents/{document_id}/pdf")
def demo_pdf(document_id: UUID):
    try:
        with api_connection() as conn, read_snapshot(conn):
            document = conn.execute(
                "SELECT 1 FROM sources WHERE active_document_id = %s AND corpus = 'demo'",
                (document_id,),
            ).fetchone()
            if document is None:
                raise HTTPException(404, "Demo document is unavailable.")
            data = _pdf_bytes(conn, document_id)
    except (ValueError, DatabaseError) as exc:
        raise HTTPException(503, "Evidence database unavailable.") from exc
    return Response(data, media_type="application/pdf")

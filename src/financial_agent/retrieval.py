"""Filtered PostgreSQL full-text and pgvector retrieval."""

from dataclasses import dataclass
from itertools import zip_longest

from .embeddings import MODEL_KEY, MiniLM

EVIDENCE_FIELDS = """
    e.id, e.document_id, e.page, e.printed_page, e.kind, e.metric, e.basis, e.body,
    e.location, d.source_id, d.institution, d.period AS report_period,
    d.title, d.quarter_end, d.report_date, d.file_name, d.sha256, d.parser_version,
    s.corpus, s.source_url
"""
ACTIVE_EVIDENCE = """
    FROM evidence e JOIN documents d ON e.document_id = d.id
    JOIN sources s ON s.active_document_id = d.id
"""
EVIDENCE_SCOPE = """
    s.corpus = %(corpus)s AND d.institution = %(institution)s
    AND e.basis = %(basis)s AND e.metric = %(metric)s AND e.kind = %(kind)s
"""
FILTER = EVIDENCE_SCOPE + " AND d.period = %(period)s"
QUARTERLY_FACT = "f.scope = 'consolidated' AND f.period_window = 'quarter'"
RANKING_FILTER = (
    FILTER
    + f"""
    AND (
        %(fact_period)s::text IS NULL
        OR EXISTS (
            SELECT 1 FROM facts f
            WHERE f.evidence_id = e.id AND f.document_id = d.id
              AND f.period = %(fact_period)s AND {QUARTERLY_FACT}
        )
    )
"""
)


@dataclass(frozen=True)
class Subquery:
    institution: str
    period: str
    metric: str
    kind: str
    text: str
    basis: str = "reported"
    corpus: str = "demo"
    fact_period: str | None = None


def query_facts(
    conn, subquery: Subquery, periods: list[str], *, across_reports: bool = False
) -> list[dict]:
    scope = EVIDENCE_SCOPE if across_reports else FILTER
    return conn.execute(
        f"""
        SELECT {EVIDENCE_FIELDS}, f.id AS fact_id, f.period, f.period_window,
               f.scope, f.amount, f.restated, e.location->>'currency' AS currency,
               e.location->>'unit' AS unit
        {ACTIVE_EVIDENCE}
        JOIN facts f ON f.evidence_id = e.id AND f.document_id = d.id
        WHERE {scope} AND f.period = ANY(%(fact_periods)s)
          AND {QUARTERLY_FACT}
        ORDER BY d.source_id, f.period
        """,
        vars(subquery) | {"fact_periods": periods},
    ).fetchall()


def active_evidence(conn, ids, corpus: str = "demo") -> list[dict]:
    return conn.execute(
        f"""
        SELECT {EVIDENCE_FIELDS}, d.page_count
        {ACTIVE_EVIDENCE}
        WHERE e.id = ANY(%s) AND s.corpus = %s
        """,
        (list(ids), corpus),
    ).fetchall()


def reciprocal_rank_fusion(*rankings: list[dict], limit: int) -> list[dict]:
    scores = {}
    rows = {}
    for ranking in rankings:
        for rank, row in enumerate(ranking, start=1):
            evidence_id = row["id"]
            rows[evidence_id] = row
            scores[evidence_id] = scores.get(evidence_id, 0.0) + 1.0 / (60 + rank)
    ordered = sorted(rows, key=lambda evidence_id: (-scores[evidence_id], evidence_id))
    return [rows[evidence_id] for evidence_id in ordered[:limit]]


class Retriever:
    def __init__(self, conn, mode: str = "keyword", model: MiniLM | None = None):
        if mode not in {"keyword", "vector", "hybrid"} or (mode != "keyword" and model is None):
            raise ValueError("Vector and hybrid retrieval require a loaded embedding model")
        self.conn = conn
        self.mode = mode
        self.model = model

    def keyword(self, params) -> list[dict]:
        return self.conn.execute(
            f"""
            SELECT {EVIDENCE_FIELDS}
            {ACTIVE_EVIDENCE}
            CROSS JOIN websearch_to_tsquery('english', %(text)s) AS query
            WHERE {RANKING_FILTER} AND e.search_text @@ query
            ORDER BY ts_rank_cd(e.search_text, query) DESC, e.id
            LIMIT %(limit)s
            """,
            params,
        ).fetchall()

    def vector(self, params) -> list[dict]:
        return self.conn.execute(
            f"""
            WITH eligible AS MATERIALIZED (
                SELECT {EVIDENCE_FIELDS}, v.embedding
                {ACTIVE_EVIDENCE}
                JOIN evidence_embeddings link ON link.evidence_id = e.id
                JOIN embeddings v USING (model_key, content_hash)
                WHERE {RANKING_FILTER} AND v.model_key = %(model)s
            )
            SELECT * FROM eligible
            ORDER BY embedding <=> %(query_vector)s::vector, id
            LIMIT %(limit)s
            """,
            params,
        ).fetchall()

    def search(self, subqueries: list[Subquery], limit: int = 5) -> list[dict]:
        if limit < 1:
            raise ValueError("The candidate limit must be positive")
        embeddings = {}
        if self.model is not None:
            texts = list(dict.fromkeys(q.text for q in subqueries))
            embeddings = dict(zip(texts, self.model.encode(texts), strict=True))
        ranked = []
        for query in subqueries:
            params = vars(query) | {"limit": limit}
            keywords = self.keyword(params) if self.mode != "vector" else []
            vectors = []
            if self.mode != "keyword":
                vectors = self.vector(
                    params
                    | {
                        "model": MODEL_KEY,
                        "query_vector": str(embeddings[query.text]),
                    }
                )
            ranked.append(
                reciprocal_rank_fusion(keywords, vectors, limit=limit)
                if self.mode == "hybrid"
                else keywords or vectors
            )

        # Give each subquestion a turn before filling the remaining candidate slots.
        results = {}
        for group in zip_longest(*ranked):
            for row in group:
                if row is None:
                    continue
                results.setdefault(row["id"], row)
                if len(results) == limit:
                    return list(results.values())
        return list(results.values())

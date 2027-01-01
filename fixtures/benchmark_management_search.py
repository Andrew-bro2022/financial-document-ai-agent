"""Measure paraphrase retrieval and the room for reranking within reviewed report scopes."""

import argparse
import json
from collections import Counter
from dataclasses import replace
from time import perf_counter

from financial_agent.embeddings import MODEL_KEY, MiniLM, ModelUnavailable, index_active_evidence
from financial_agent.evaluation import _percentile
from financial_agent.models import CORPORA, load_sources
from financial_agent.retrieval import ACTIVE_EVIDENCE, FILTER, Retriever, Subquery
from financial_agent.storage import connect, migrate, read_snapshot

PARAPHRASES = (
    "What did executives give as reasons for the change?",
    "Which factors explain the movement in quarterly profit?",
    "What drove the change in reported net income?",
)


def benchmark(conn, sources, model: MiniLM) -> dict:
    # Keep missing reports separate from reports with no reviewed explanation.
    active = {
        row["id"]
        for row in conn.execute("SELECT id FROM sources WHERE active_document_id IS NOT NULL")
    }
    missing = [source.id for source in sources if source.id not in active]
    if missing:
        raise ValueError(
            f"Import the demo and official reports first. Missing: {', '.join(missing)}"
        )
    queries = [
        Subquery(
            source.institution, source.period, "net_income", "management", "", corpus=source.corpus
        )
        for source in sources
    ]
    pools = [
        {
            row["id"]
            for row in conn.execute(f"SELECT e.id {ACTIVE_EVIDENCE} WHERE {FILTER}", vars(query))
        }
        for query in queries
    ]

    results = {}
    for mode in ("keyword", "vector", "hybrid"):
        retriever = Retriever(conn, mode, model if mode != "keyword" else None)
        covered_hits = covered_queries = empty_matches = 0
        durations = []
        for query, pool in zip(queries, pools, strict=True):
            for text in PARAPHRASES:
                start = perf_counter()
                candidates = retriever.search([replace(query, text=text)], limit=5)
                durations.append((perf_counter() - start) * 1000)
                ids = [row["id"] for row in candidates]
                if any(eid not in pool for eid in ids):
                    raise RuntimeError(
                        "Ranked search returned evidence outside the reviewed scope."
                    )
                if pool:
                    covered_queries += 1
                    covered_hits += bool(ids)
                else:
                    empty_matches += not ids
        results[mode] = {
            "covered_scope_hits": covered_hits,
            "covered_scope_queries": covered_queries,
            "empty_scopes_respected": empty_matches,
            "empty_scope_queries": len(durations) - covered_queries,
            "retrieval_p50_ms": _percentile(durations, 0.5),
            "retrieval_p95_ms": _percentile(durations, 0.95),
        }
    return {
        "candidate_pool_sizes": dict(sorted(Counter(map(len, pools)).items())),
        "scopes_with_reranking_opportunity": sum(len(pool) > 1 for pool in pools),
        "paraphrases": PARAPHRASES,
        "embedding_model": MODEL_KEY,
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--download-model", action="store_true", help="Populate the local MiniLM cache."
    )
    args = parser.parse_args()
    try:
        model = MiniLM(allow_download=args.download_model)
        sources = [source for corpus in CORPORA for source in load_sources(corpus)]
        with connect() as conn:
            conn.autocommit = True
            migrate(conn)
            for corpus in CORPORA:
                index_active_evidence(conn, model, corpus)
            with read_snapshot(conn):
                report = benchmark(conn, sources, model)
    except (ModelUnavailable, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

"""Small, manually labelled fixture smoke evaluation."""

import json
from dataclasses import replace
from math import ceil
from time import perf_counter

from .embeddings import MODEL_KEY, MiniLM, index_active_evidence
from .models import ROOT
from .retrieval import Retriever
from .storage import read_snapshot
from .workflow import answer_question, parse_question


def _reference(row) -> tuple:
    return row["institution"], row["page"], row["location"].get("column_label")


def _percentile(samples, fraction):
    return round(sorted(samples)[ceil(len(samples) * fraction) - 1], 3)


def run_evaluation(conn, mode: str, model: MiniLM | None, mode_reason: str | None):
    cases = json.loads((ROOT / "eval/demo.json").read_text(encoding="utf-8"))
    if model is not None:
        index_active_evidence(conn, model)
    retriever = Retriever(conn, mode, model)
    recalls, durations, failures = [], [], []
    status_correct = calc_correct = calc_total = 0
    coverage_hits = coverage_total = 0
    for case in cases:
        question = case["question"]
        queries = parse_question(question).subqueries()
        if "retrieval_text" in case:
            queries = [replace(q, text=case["retrieval_text"]) for q in queries]
        start = perf_counter()
        with read_snapshot(conn):
            retrieved = retriever.search(queries, limit=5)
        durations.append((perf_counter() - start) * 1000)
        expected = {tuple(ref) for ref in case["required"]}
        found = {_reference(row) for row in retrieved}
        if expected:
            hits = len(expected & found)
            recalls.append(hits / len(expected))
            if hits < len(expected):
                failures.append({"case": case["id"], "retrieval_missing": sorted(expected - found)})
        response = answer_question(conn, question, mode, model, mode_reason=mode_reason)
        status_correct += response["status"] == case["status"]
        if response["status"] != case["status"]:
            failures.append({"case": case["id"], "status": response["status"]})
        if "calculations" in case:
            calc_total += 1
            observed = {
                row["institution"]: [
                    row["current"]["amount"],
                    row["prior"]["amount"],
                    row["delta"],
                    row["yoy_pct"],
                ]
                for row in response["calculations"]
            }
            calc_correct += observed == case["calculations"]
            if observed != case["calculations"]:
                failures.append({"case": case["id"], "calculation_mismatch": observed})
        verified_ids = {row["id"] for row in response["evidence"] if _reference(row) in expected}
        for claim in response["claims"]:
            coverage_total += 1
            claim_ids = set(claim["evidence_ids"])
            coverage_hits += bool(claim_ids) and claim_ids <= verified_ids
    return {
        "corpus": "demo",
        "answer_mode": "template",
        "retrieval_mode": mode,
        "mode_reason": mode_reason,
        "requested_cases": len(cases),
        "model_key": MODEL_KEY if model is not None else None,
        "evidence_recall_at_5": round(sum(recalls) / len(recalls), 4),
        "recall_denominator": len(recalls),
        "expected_status": {"passed": status_correct, "total": len(cases)},
        "calculation_cases": {"passed": calc_correct, "total": calc_total},
        "gold_cited_claims": {"passed": coverage_hits, "total": coverage_total},
        "retrieval_ms": {"p50": _percentile(durations, 0.5), "p95": _percentile(durations, 0.95)},
        "external_inference_cost": 0,
        "failures": failures,
    }

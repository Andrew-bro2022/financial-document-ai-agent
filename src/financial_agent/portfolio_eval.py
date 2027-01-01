"""Score the portfolio baseline and expanded official-report suite."""

import json
import re
from collections import Counter
from dataclasses import replace
from decimal import Decimal
from time import perf_counter

from .embeddings import MODEL_KEY, index_active_evidence
from .evaluation import _percentile
from .ingest import parse_amount
from .models import ROOT
from .retrieval import Retriever
from .storage import read_snapshot
from .workflow import answer_question, parse_question


def label_period(evidence) -> str:
    location = evidence["location"]
    if "fact_period" in location:
        return location["fact_period"]
    label = location.get("column_label", "")
    match = re.fullmatch(r"(FY\d{4} Q[1-4]) Quarter(?: \(restated\))?", label)
    return match[1] if match else ""


def reference(evidence):
    return (
        evidence["institution"],
        evidence["report_period"],
        evidence["page"],
        label_period(evidence),
    )


def required_evidence(item, request):
    refs = set()
    for label in item["expected"]:
        key = (label["institution"], request.period, label["page"])
        if item["kind"] == "management":
            refs.add((*key, ""))
        else:
            refs.add((*key, request.period))
            if len(request.fact_periods()) == 2:
                refs.add(
                    (
                        label["institution"],
                        request.baseline or request.period,
                        label.get("prior_page", label["page"]),
                        request.fact_periods()[1],
                    )
                )
    return refs


def _matches_source(row, label, period, *, prior=False):
    prefix = "prior_" if prior else ""
    return (
        row["report_period"] == period
        and row["page"] == label.get(prefix + "page", label["page"])
        and row["printed_page"] == label.get(prefix + "printed_page", row["printed_page"])
        and row["source_id"] == label.get(prefix + "source_id", row["source_id"])
    )


def claim_supported(claim, label, answer, request):
    if label is None or claim["metric"] != request.metric:
        return False
    evidence = {item["id"]: item for item in answer["evidence"]}
    refs = [evidence.get(eid) for eid in claim["evidence_ids"]]
    if not refs or any(
        row is None
        or row["institution"] != label["institution"]
        or row["metric"] != request.metric
        or row["corpus"] != request.corpus
        for row in refs
    ):
        return False

    if request.intent == "management":
        return (
            len(refs) == 1
            and _matches_source(refs[0], label, request.period)
            and refs[0]["kind"] == "management"
            and label["excerpt_includes"].casefold() in claim["text"].casefold()
            and claim["text"] in refs[0]["body"]
        )
    if request.intent == "fact":
        return (
            len(refs) == 1
            and _matches_source(refs[0], label, request.period)
            and label_period(refs[0]) == request.period
            and parse_amount(refs[0]["location"]["raw_value"]) == Decimal(label["current"])
            and Decimal(claim["amount"]) == Decimal(label["current"])
            and (claim["currency"], claim["unit"]) == ("CAD", "millions")
        )
    calculation = answer["calculations"][claim["calculation_index"]]
    if len(refs) != 2 or calculation["institution"] != label["institution"]:
        return False
    for key, source, period in zip(("current", "prior"), refs, request.fact_periods(), strict=True):
        fact = calculation[key]
        source_period = request.baseline if key == "prior" and request.baseline else request.period
        if (
            fact["evidence_id"] != source["id"]
            or not _matches_source(source, label, source_period, prior=key == "prior")
            or fact["period"] != period
            or label_period(source) != period
            or parse_amount(source["location"]["raw_value"]) != Decimal(label[key])
            or Decimal(fact["amount"]) != Decimal(label[key])
        ):
            return False
    cross_quarter = request.baseline is not None
    pct_key = "change_pct" if cross_quarter else "yoy_pct"
    return (
        (calculation["currency"], calculation["unit"]) == ("CAD", "millions")
        and calculation["comparison_type"]
        == ("cross_quarter" if cross_quarter else "year_over_year")
        and calculation["delta"] == label["delta"]
        and pct_key in calculation
        and calculation[pct_key] == label[pct_key]
        and (label[pct_key] is not None or bool(calculation.get("note")))
    )


def _matches_missing(expected, actual):
    if len(expected) != len(actual):
        return False
    if expected and isinstance(expected[0], dict):
        fields = ("institution", "report_period")
        return {tuple(item.get(field) for field in fields) for item in actual} == {
            tuple(item[field] for field in fields) for item in expected
        }
    return {item.get("institution") for item in actual} == set(expected)


def evaluate_portfolio(
    conn, corpus, split, mode, model, mode_reason, generator=None, *, expanded=False
):
    label_file = "expanded.json" if expanded else "portfolio.json"
    labels = json.loads((ROOT / "eval" / label_file).read_text(encoding="utf-8"))
    cases = [
        case
        for case in labels
        if corpus in {"all", case["corpus"]} and split in {"all", case["split"]}
    ]
    if not cases:
        raise ValueError("No labelled cases match the selected corpus and split.")
    if model is not None:
        for scope in sorted({case["corpus"] for case in cases}):
            index_active_evidence(conn, model, scope)
    retriever = Retriever(conn, mode, model)
    counts = Counter()
    recall, recall_ten, retrieval_ms, response_ms, failures = [], [], [], [], []
    for case in cases:
        request = parse_question(case["question"], case["corpus"])
        queries = request.subqueries()
        if request.baseline:
            queries = [
                subquery
                for query in queries
                for subquery in (
                    replace(query, fact_period=query.period),
                    replace(query, period=request.baseline, fact_period=request.baseline),
                )
            ]
        start = perf_counter()
        with read_snapshot(conn):
            ranked = retriever.search(queries, limit=10 if expanded else 5)
        retrieval_ms.append((perf_counter() - start) * 1000)
        found = {reference(row) for row in ranked[:5]}
        top_ten = {reference(row) for row in ranked} if expanded else set()
        required = required_evidence(case, request)
        if required:
            recall.append(len(found & required) / len(required))
            if expanded:
                recall_ten.append(len(top_ten & required) / len(required))
        start = perf_counter()
        answer = answer_question(
            conn,
            case["question"],
            mode,
            model,
            mode_reason=mode_reason,
            corpus=case["corpus"],
            generator=generator,
        )
        response_ms.append((perf_counter() - start) * 1000)
        by_bank = {label["institution"]: label for label in case["expected"]}
        hits = [
            claim_supported(claim, by_bank.get(claim["institution"]), answer, request)
            for claim in answer["claims"]
        ]
        counts["claims"] += len(hits)
        counts["supported"] += sum(hits)
        counts["status"] += answer["status"] == case["status"]
        missing_matches = _matches_missing(case.get("missing", []), answer["missing"])
        if case["kind"] == "missing":
            passed = (
                answer["status"] == case["status"]
                and not answer["claims"]
                and not answer["calculations"]
                and missing_matches
            )
        else:
            counts["false_refusals"] += case["status"] == "answered" and answer["status"] in {
                "insufficient_evidence",
                "partial",
            }
            passed = (
                answer["status"] == case["status"]
                and len(hits) == len(by_bank)
                and all(hits)
                and set(by_bank) == {claim["institution"] for claim in answer["claims"]}
                and missing_matches
            )
        if case.get("missing"):
            counts["missing_total"] += 1
            counts["missing_pass"] += passed
        if case["kind"] in {"comparison", "quarter_comparison"}:
            counts["calculation_total"] += 1
            counts["calculation_pass"] += passed
        if not passed or required - found:
            failures.append(
                {
                    "id": case["id"],
                    "answer_passed": passed,
                    "status": answer["status"],
                    "retrieval_missing": sorted(required - found),
                    **({"retrieval_missing_at_10": sorted(required - top_ten)} if expanded else {}),
                }
            )
    return {
        "suite": "expanded-v1" if expanded else "portfolio-v1",
        "corpus": corpus,
        "split": split,
        "retrieval_mode": mode,
        "mode_reason": mode_reason,
        "generation_requested": "model" if generator else "template",
        "embedding_model": MODEL_KEY if model else None,
        "cases": len(cases),
        "recall_at_5": round(sum(recall) / len(recall), 4) if recall else None,
        **(
            {"recall_at_10": round(sum(recall_ten) / len(recall_ten), 4) if recall_ten else None}
            if expanded
            else {}
        ),
        "recall_denominator": len(recall),
        "citation_support": {"passed": counts["supported"], "total": counts["claims"]},
        "expected_status": {"passed": counts["status"], "total": len(cases)},
        "calculation_correctness": {
            "passed": counts["calculation_pass"],
            "total": counts["calculation_total"],
        },
        "missing_evidence": {
            "passed": counts["missing_pass"],
            "total": counts["missing_total"],
            "false_refusals": counts["false_refusals"],
        },
        "retrieval_ms": {
            "p50": _percentile(retrieval_ms, 0.5),
            "p95": _percentile(retrieval_ms, 0.95),
        },
        "answer_ms": {"p50": _percentile(response_ms, 0.5), "p95": _percentile(response_ms, 0.95)},
        "external_inference_cost": 0 if generator is None else None,
        "failures": failures,
    }

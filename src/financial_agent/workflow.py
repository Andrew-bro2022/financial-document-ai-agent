"""Deterministic query routing, evidence selection and PDF citation verification."""

import logging
import re
from contextlib import ExitStack
from dataclasses import dataclass, replace
from hashlib import sha256
from time import perf_counter
from typing import TypedDict
from unicodedata import normalize

import httpx
import pymupdf
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from psycopg import Connection, DatabaseError

from .embeddings import MODEL_KEY, MiniLM, index_active_evidence
from .generation import ExtractiveModel
from .ingest import COLUMN, ROW, ParseError, parse_amount
from .metrics import compare, display
from .models import METRICS, load_sources, previous_year
from .official import matches_printed_page, matches_quarter_column, matches_row_label, region
from .retrieval import Retriever, Subquery, active_evidence, query_facts
from .storage import read_snapshot

LOGGER = logging.getLogger(__name__)
BANKS = "Maple Bank and Harbour Bank"
DEMO_QUESTION = f"How did reported net income change year over year for {BANKS} in FY2025 Q2?"
DEMO_MANAGEMENT = (
    f"What did management attribute the change in reported net income for {BANKS} in FY2025 Q2 to?"
)
METRIC_PATTERN = r"(reported net income|reported total revenue|total revenue)"
BANK_SCOPE = r" for ([\w &.,'-]+?)"
FISCAL_QUARTER = r"(FY\d{4} Q[1-4])"
QUERY_SCOPE = rf"{BANK_SCOPE} in {FISCAL_QUARTER}"
FRENCH_METRICS = {
    "bénéfice net déclaré": "net_income",
    "résultat net déclaré": "net_income",
    "revenu total": "total_revenue",
    "revenu total déclaré": "total_revenue",
    "revenus totaux": "total_revenue",
    "revenus totaux déclarés": "total_revenue",
}
FRENCH_METRIC = f"({'|'.join(FRENCH_METRICS)})"
FRENCH_BANK_SCOPE = r" pour ([\w &.,'-]+?)"
FRENCH_QUARTER = r"(FY\d{4} Q[1-4]|T[1-4] (?:de l'exercice )?\d{4})"
FRENCH_SCOPE = rf"{FRENCH_BANK_SCOPE} (?:au|en) {FRENCH_QUARTER}"
FRENCH_CHANGE = rf"Comment (?:le|les) {FRENCH_METRIC} (?:a-t-il|ont-ils) évolué"
FRENCH_OFFICIAL_BANKS = {
    "banque royale du canada": "RBC",
    "banque scotia": "Scotiabank",
    "banque de nouvelle-écosse": "Scotiabank",
    "groupe banque td": "TD",
    "banque toronto-dominion": "TD",
    "banque de montréal": "BMO",
    "banque canadienne impériale de commerce": "CIBC",
}
TEMPLATES = (
    ("comparison", rf"How did {METRIC_PATTERN} change year over year{QUERY_SCOPE}"),
    (
        "quarter_comparison",
        rf"How did {METRIC_PATTERN} change{BANK_SCOPE} from {FISCAL_QUARTER} to {FISCAL_QUARTER}",
    ),
    ("fact", rf"What was {METRIC_PATTERN}{QUERY_SCOPE}"),
    (
        "management",
        rf"What did management attribute the change in {METRIC_PATTERN}{QUERY_SCOPE} to",
    ),
    ("management", rf"What did management say drove the change in {METRIC_PATTERN}{QUERY_SCOPE}"),
    ("management", rf"How did management explain the change in {METRIC_PATTERN}{QUERY_SCOPE}"),
    ("comparison", rf"{FRENCH_CHANGE} (?:sur un an|d'une année à l'autre){FRENCH_SCOPE}"),
    (
        "quarter_comparison",
        rf"{FRENCH_CHANGE}{FRENCH_BANK_SCOPE} du {FRENCH_QUARTER} au {FRENCH_QUARTER}",
    ),
    ("fact", rf"(?:Quel était le|Quels étaient les) {FRENCH_METRIC}{FRENCH_SCOPE}"),
    (
        "management",
        rf"Comment la direction a-t-elle expliqué la variation (?:du|des) "
        rf"{FRENCH_METRIC}{FRENCH_SCOPE}",
    ),
)


class CitationError(ValueError):
    pass


class UnsupportedQuestion(ValueError):
    pass


@dataclass(frozen=True)
class Request:
    intent: str
    institutions: tuple[str, ...]
    metric: str
    period: str
    corpus: str = "demo"
    baseline: str | None = None

    def fact_periods(self) -> list[str]:
        if self.baseline is not None:
            return [self.period, self.baseline]
        if self.intent == "comparison":
            return [self.period, previous_year(self.period)]
        return [self.period]

    def subqueries(self):
        kind = "management" if self.intent == "management" else "table_cell"
        text = "management attributed" if kind == "management" else METRICS[self.metric]
        if kind == "management" and self.corpus == "official":
            text = "earnings OR decrease"
        return [
            Subquery(bank, self.period, self.metric, kind, text, corpus=self.corpus)
            for bank in self.institutions
        ]


def canonical_quarter(label: str) -> str:
    """Normalize a quarter label matched by one of the question templates."""
    label = label.upper()
    if label.startswith("T"):
        return f"FY{label[-4:]} Q{label[1]}"
    return label


def parse_question(question: str, corpus: str = "demo") -> Request:
    known = {source.institution.casefold(): source.institution for source in load_sources(corpus)}
    if corpus == "official":
        known.update(
            {
                "royal bank of canada": "RBC",
                "bank of nova scotia": "Scotiabank",
                "td bank group": "TD",
                "toronto-dominion bank": "TD",
                "bank of montreal": "BMO",
                "canadian imperial bank of commerce": "CIBC",
            }
        )
        known.update(FRENCH_OFFICIAL_BANKS)
    normalized = " ".join(normalize("NFC", question).replace("’", "'").split()).rstrip("? ")
    for intent, pattern in TEMPLATES:
        match = re.fullmatch(pattern, normalized, re.I)
        if match:
            label, entities, first_period, *later = match.groups()
            baseline = canonical_quarter(first_period) if later else None
            period = canonical_quarter(later[0] if later else first_period)
            if baseline and baseline >= period:
                raise UnsupportedQuestion("Select an earlier baseline quarter and a later quarter.")
            label = label.casefold()
            french = label in FRENCH_METRICS
            if french:
                metric = FRENCH_METRICS[label]
            else:
                english_label = label.removeprefix("reported ")
                metric = next(key for key, name in METRICS.items() if english_label == name)
            conjunction = "et" if french else "and"
            banks = re.split(
                rf"\s*,\s*(?:{conjunction}\s+)?|\s+{conjunction}\s+", entities, flags=re.I
            )
            if french:
                banks = [re.sub(r"^(?:le |la |les |l')", "", bank, flags=re.I) for bank in banks]
            institutions = tuple(dict.fromkeys(known.get(bank.casefold(), bank) for bank in banks))
            return Request(intent, institutions, metric, period, corpus, baseline)
    raise UnsupportedQuestion(
        "Use a supported reported-metric question with a bank and the fiscal quarter or quarters."
    )


def result(mode: str, status: str, *, reason: str | None = None, mode_reason: str | None = None):
    return {
        "status": status,
        "claims": [],
        "calculations": [],
        "evidence": [],
        "missing": [{"reason": reason}] if reason else [],
        "mode": mode,
        "mode_reason": mode_reason,
        "model_key": MODEL_KEY if mode in {"vector", "hybrid"} else None,
    }


def _normalize(text: str) -> str:
    return " ".join(text.split())


def _pdf_bytes(conn, document_id):
    row = conn.execute("SELECT pdf FROM documents WHERE id = %s", (document_id,)).fetchone()
    if row is None:
        raise CitationError("The cited document version is missing.")
    return row["pdf"]


def _checked_text(pdf, page_number, bbox, expected, *, official=False) -> None:
    if not (1 <= page_number <= len(pdf)) or bbox is None:
        raise CitationError("A citation has an invalid page or bounding box.")
    page = pdf[page_number - 1]
    rect = pymupdf.Rect(bbox)
    if rect.is_empty or not page.rect.contains(rect):
        raise CitationError("A citation bounding box falls outside the PDF page.")
    actual = region(page, bbox) if official else _normalize(page.get_textbox(rect))
    if actual != _normalize(expected):
        raise CitationError(
            f"The PDF content does not match the cited excerpt on page {page_number}."
        )


def verify_citations(conn, expected: dict, corpus: str = "demo") -> list[dict]:
    """Resolve references again under the active-version snapshot and check the actual PDF."""
    citations = {row["id"]: row for row in active_evidence(conn, expected, corpus)}
    if citations.keys() != expected.keys():
        raise CitationError("A citation does not belong to an active report.")
    pdfs = {}
    with ExitStack() as stack:
        for evidence_id, original in expected.items():
            row = citations[evidence_id]
            fields = (
                "document_id",
                "page",
                "institution",
                "report_period",
                "metric",
                "basis",
                "kind",
                "printed_page",
                "body",
                "location",
            )
            if any(original[field] != row[field] for field in fields):
                raise CitationError("A citation does not match its source record.")
            doc_id = row["document_id"]
            if doc_id not in pdfs:
                data = _pdf_bytes(conn, doc_id)
                if sha256(data).hexdigest() != row["sha256"]:
                    raise CitationError("The source PDF does not match its recorded content hash.")
                pdfs[doc_id] = stack.enter_context(pymupdf.open(stream=data, filetype="pdf"))
            pdf = pdfs[doc_id]
            page, location = row["page"], row["location"]
            official = corpus == "official"
            if row["page_count"] != len(pdf) or not 1 <= page <= len(pdf):
                raise CitationError("The citation references an invalid physical page.")
            if official:
                printed_matches = matches_printed_page(
                    region(pdf[page - 1], location["printed_bbox"]), row["printed_page"]
                )
            else:
                printed_matches = (
                    f"Printed page: {row['printed_page']}" in pdf[page - 1].get_text().splitlines()
                )
            if not printed_matches:
                raise CitationError("The printed page label does not match the source PDF.")
            if row["kind"] == "table_cell":
                _checked_text(pdf, page, location["bbox"], location["raw_value"], official=official)
                _checked_text(
                    pdf, page, location["row_bbox"], location["row_label"], official=official
                )
                _checked_text(
                    pdf,
                    location["header_page"],
                    location["header_bbox"],
                    location["column_label"],
                    official=official,
                )
            else:
                _checked_text(pdf, page, location["bbox"], row["body"], official=official)
    return [{k: v for k, v in citations[eid].items() if k != "page_count"} for eid in expected]


def _missing(subquery: Subquery, reason: str, *, periods: list[str] | None = None):
    report = f"{subquery.institution} quarterly report for {subquery.period}"
    return {
        "institution": subquery.institution,
        "report_period": subquery.period,
        "metric": subquery.metric,
        "required_periods": periods or [subquery.period],
        "needed": (
            f"Reviewed management discussion in the {report}"
            if subquery.kind == "management"
            else report
        ),
        "reason": reason,
    }


def _verify_fact(fact: dict) -> None:
    location = fact["location"]
    if fact["corpus"] == "official":
        if (
            location["fact_period"] != fact["period"]
            or not matches_row_label(fact["source_id"], fact["metric"], location["row_label"])
            or not matches_quarter_column(
                location["column_label"], fact["quarter_end"], fact["report_period"], fact["period"]
            )
            or fact["basis"] != "reported"
            or fact["period_window"] != "quarter"
            or fact["restated"]
            or parse_amount(location["raw_value"]) != fact["amount"]
        ):
            raise CitationError("An official fact does not match its reviewed PDF cell.")
        return
    column = COLUMN.fullmatch(location["column_label"])
    row = ROW.fullmatch(location["row_label"])
    if (
        not column
        or not row
        or column[1].upper() != fact["period"]
        or column[2].lower() != fact["period_window"]
        or row[1].lower() != fact["basis"]
        or row[2].lower() != METRICS[fact["metric"]]
        or bool(column[3] or row[3]) != fact["restated"]
        or parse_amount(location["raw_value"]) != fact["amount"]
    ):
        raise CitationError("A structured fact does not match its cited PDF cell.")


def _original_quarter(disclosures: list[dict], period: str) -> dict | None:
    """Keep the original quarter and check other indexed disclosures of the same figure."""
    originals = [row for row in disclosures if row["report_period"] == period]
    if not originals:
        return None
    original = originals[0]
    if any(row["restated"] for row in disclosures):
        raise ValueError(f"A disclosure flags {period} as restated and requires reconciliation.")
    comparable = ("amount", "currency", "unit", "basis", "scope", "period_window")
    if any(
        any(row[field] != original[field] for field in comparable) for row in disclosures
    ) or any(row["quarter_end"] != original["quarter_end"] for row in originals):
        raise ValueError(
            f"Indexed disclosures disagree on the reported figure or basis for {period}."
        )
    return original


def _comparison_issue(query, reason, rows, periods):
    return _missing(query, reason, periods=periods) | {
        "needed": "Reconciled reported quarterly figures",
        "evidence_ids": [row["id"] for row in rows],
    }


def _cross_quarter_inputs(query, periods, rows, cited):
    inputs, missing = [], []
    for period in periods:
        quarter_query = replace(query, period=period)
        disclosures = [row for row in rows if row["period"] == period]
        try:
            original = _original_quarter(disclosures, period)
        except ValueError as exc:
            cited.update((row["id"], row) for row in disclosures)
            missing.append(_comparison_issue(quarter_query, str(exc), disclosures, [period]))
            continue
        if original is None:
            missing.append(
                _missing(
                    quarter_query,
                    "The original quarterly report or its verified figure is unavailable.",
                )
            )
            continue
        cited[original["id"]] = original
        if original["amount"] is None:
            missing.append(
                _missing(quarter_query, "The original report has no numeric quarterly value.")
                | {
                    "needed": "A reported quarterly figure",
                    "evidence_ids": [original["id"]],
                }
            )
            continue
        inputs.append(original)
    return inputs, missing


def _assemble(request: Request, candidates: dict, mode: str, mode_reason: str | None):
    answer = result(mode, "insufficient_evidence", mode_reason=mode_reason)
    cited = {}
    for query in request.subqueries():
        claim = {
            "institution": query.institution,
            "report_period": query.period,
            "metric": query.metric,
            "kind": request.intent,
        }
        if request.intent == "management":
            evidence = candidates[query.institution]
            if len(evidence) != 1:
                answer["missing"].append(
                    _missing(query, "Management explanation is missing or ambiguous.")
                )
                cited.update((row["id"], row) for row in evidence)
                continue
            row = evidence[0]
            claim.update(text=row["body"], evidence_ids=[row["id"]])
            cited[row["id"]] = row
        else:
            periods = request.fact_periods()
            across_quarters = request.baseline is not None
            rows = candidates[query.institution]
            for row in rows:
                _verify_fact(row)
            if across_quarters:
                inputs, issues = _cross_quarter_inputs(query, periods, rows, cited)
                if issues:
                    answer["missing"].extend(issues)
                    continue
            else:
                cited.update((row["id"], row) for row in rows)
                matches = {period: [r for r in rows if r["period"] == period] for period in periods}
                unavailable = [period for period, facts in matches.items() if not facts]
                if unavailable or any(len(facts) > 1 for facts in matches.values()):
                    reason = (
                        "Required quarterly facts are missing."
                        if unavailable
                        else "Multiple active reports contain competing facts."
                    )
                    answer["missing"].append(
                        _missing(query, reason, periods=unavailable or periods)
                    )
                    continue
                inputs = [matches[period][0] for period in periods]
            current = inputs[0]
            claim.update(evidence_ids=[row["id"] for row in inputs])
            if len(periods) == 2:
                prior = inputs[1]
                try:
                    change = compare(current, prior, across_quarters=across_quarters)
                except ValueError as exc:
                    issue = _comparison_issue(query, str(exc), inputs, periods)
                    answer["missing"].append(issue)
                    continue
                calculation = {
                    "institution": query.institution,
                    "metric": query.metric,
                    "currency": current["currency"],
                    "unit": current["unit"],
                    "current": _input(current),
                    "prior": _input(prior),
                    "delta": display(change.delta),
                    "comparison_type": ("cross_quarter" if across_quarters else "year_over_year"),
                    "note": change.note,
                }
                percent_key = "change_pct" if across_quarters else "yoy_pct"
                calculation[percent_key] = (
                    display(change.yoy_pct) if change.yoy_pct is not None else None
                )
                claim["calculation_index"] = len(answer["calculations"])
                answer["calculations"].append(calculation)
            else:
                if current["amount"] is None or current["restated"]:
                    answer["missing"].append(
                        _missing(query, "The report cell is blank or flagged for restatement.")
                    )
                    continue
                claim.update(
                    amount=display(current["amount"]),
                    currency=current["currency"],
                    unit=current["unit"],
                    fact_id=current["fact_id"],
                )
        answer["claims"].append(claim)

    if answer["claims"]:
        answer["status"] = "partial" if answer["missing"] else "answered"
    return answer, cited


def _input(fact: dict) -> dict:
    return {
        "fact_id": fact["fact_id"],
        "evidence_id": fact["id"],
        "period": fact["period"],
        "amount": format(fact["amount"], "f"),
    }


class QueryState(TypedDict, total=False):
    question: str
    corpus: str
    request: Request
    candidates: dict
    answer: dict
    cited: dict
    model_calls: list[dict]


@dataclass(frozen=True)
class QueryContext:
    conn: Connection
    retriever: Retriever
    mode_reason: str | None
    generator: ExtractiveModel | None


def _parse_node(state: QueryState):
    return {"request": parse_question(state["question"], state["corpus"])}


def _retrieve_node(state: QueryState, runtime: Runtime[QueryContext]):
    request, context = state["request"], runtime.context
    if request.intent == "management" and context.retriever.model is not None:
        index_active_evidence(context.conn, context.retriever.model, request.corpus)
    return {
        "candidates": {
            query.institution: (
                context.retriever.search([query])
                if query.kind == "management"
                else query_facts(
                    context.conn,
                    query,
                    request.fact_periods(),
                    across_reports=request.baseline is not None,
                )
            )
            for query in request.subqueries()
        }
    }


def _retrieval_route(state: QueryState):
    if state["request"].intent == "management" and not all(state["candidates"].values()):
        return "supplement"
    return "calculate"


def _supplement_node(state: QueryState, runtime: Runtime[QueryContext]):
    existing = state["candidates"]
    return {
        "candidates": {
            query.institution: existing[query.institution]
            or runtime.context.retriever.search(
                [replace(query, text="income OR earnings OR attributed OR losses")]
            )
            for query in state["request"].subqueries()
        }
    }


def _calculate_node(state: QueryState, runtime: Runtime[QueryContext]):
    context = runtime.context
    answer, cited = _assemble(
        state["request"], state["candidates"], context.retriever.mode, context.mode_reason
    )
    return {"answer": answer, "cited": cited}


def _generate_node(state: QueryState, runtime: Runtime[QueryContext]):
    generator = runtime.context.generator
    answer = state["answer"] | {"generation": "template"}
    calls = []
    if generator is not None and state["request"].intent == "management":
        for claim in answer["claims"]:
            try:
                quote, info = generator.select_quote(claim["text"])
                calls.append(info)
                sentences = re.split(r"(?<=[.!?])\s+", claim["text"])
                if quote not in sentences or not re.search(
                    r"attribut|reflect|driven|offset|due to|due mainly", quote, re.I
                ):
                    raise ValueError("The quote is not a supported explanatory sentence.")
                claim["text"] = quote
                claim["generation"] = "model-selected-quote"
            except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError):
                claim["generation"] = "template-fallback"
        if answer["claims"]:
            modes = {claim["generation"] for claim in answer["claims"]}
            answer["generation"] = modes.pop() if len(modes) == 1 else "mixed"
    return {"answer": answer, "model_calls": calls}


def _validate_node(state: QueryState, runtime: Runtime[QueryContext]):
    verified = verify_citations(runtime.context.conn, state["cited"], state["corpus"])
    return {"answer": state["answer"] | {"evidence": verified}}


pipeline = StateGraph(QueryState, context_schema=QueryContext)
pipeline.add_node("parse", _parse_node)
pipeline.add_node("retrieve", _retrieve_node)
pipeline.add_node("supplement", _supplement_node)
pipeline.add_node("calculate", _calculate_node)
pipeline.add_node("generate", _generate_node)
pipeline.add_node("validate", _validate_node)
pipeline.add_edge(START, "parse")
pipeline.add_edge("parse", "retrieve")
pipeline.add_conditional_edges(
    "retrieve", _retrieval_route, {"supplement": "supplement", "calculate": "calculate"}
)
pipeline.add_edge("supplement", "calculate")
pipeline.add_edge("calculate", "generate")
pipeline.add_edge("generate", "validate")
pipeline.add_edge("validate", END)
GRAPH = pipeline.compile()


def answer_question(
    conn,
    question: str,
    mode: str = "keyword",
    model: MiniLM | None = None,
    *,
    mode_reason: str | None = None,
    corpus: str = "demo",
    generator: ExtractiveModel | None = None,
) -> dict:
    start = perf_counter()
    try:
        with read_snapshot(conn, readonly=model is None):
            state = GRAPH.invoke(
                {"question": question, "corpus": corpus},
                context=QueryContext(conn, Retriever(conn, mode, model), mode_reason, generator),
            )
        answer = state["answer"]
        LOGGER.info(
            "answer corpus=%s status=%s model=%s latency_ms=%.1f calls=%s evidence=%s",
            corpus,
            answer["status"],
            answer["model_key"],
            1000 * (perf_counter() - start),
            state["model_calls"],
            [row["id"] for row in answer["evidence"]],
        )
        return answer
    except UnsupportedQuestion as exc:
        return result(mode, "insufficient_evidence", reason=str(exc), mode_reason=mode_reason)
    except (CitationError, ParseError) as exc:
        return result(mode, "error", reason=str(exc), mode_reason=mode_reason)
    except DatabaseError:
        return result(mode, "error", reason="Database query failed.", mode_reason=mode_reason)


def export_evidence(conn, evidence_id, output, corpus: str = "demo"):
    with read_snapshot(conn):
        rows = active_evidence(conn, [evidence_id], corpus)
        if not rows:
            raise CitationError("Evidence ID does not belong to an active report.")
        row = rows[0]
        verified = verify_citations(conn, {evidence_id: row}, corpus)[0]
        data = _pdf_bytes(conn, row["document_id"])
    with output.open("xb") as f:
        f.write(data)
    return verified | {"pdf_uri": f"{output.resolve().as_uri()}#page={row['page']}"}

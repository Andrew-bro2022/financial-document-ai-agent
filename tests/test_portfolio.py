import json
from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient

from financial_agent import api
from financial_agent.generation import ExtractiveModel
from financial_agent.ingest import ParseError
from financial_agent.models import ROOT, load_sources
from financial_agent.official import parse_official
from financial_agent.portfolio_eval import claim_supported, evaluate_portfolio, required_evidence
from financial_agent.storage import import_report
from financial_agent.workflow import DEMO_MANAGEMENT, DEMO_QUESTION, answer_question, parse_question

OFFICIAL_QUESTION = DEMO_QUESTION.replace("Maple Bank and Harbour Bank", "RBC and Scotiabank")
FIVE_BANKS = "RBC, Scotiabank, TD Bank Group, Bank of Montreal, and CIBC"


@pytest.fixture
def official_reports():
    reports = [(source, ROOT / "data/pdfs" / source.file) for source in load_sources("official")]
    if not all(path.is_file() for _, path in reports):
        pytest.skip("Download the reviewed official reports for official-corpus tests.")
    return [(source, path.read_bytes()) for source, path in reports]


def test_fixed_corpus_split():
    records = json.loads((ROOT / "eval/portfolio.json").read_text(encoding="utf-8"))
    assert Counter(row["kind"] for row in records) == {
        "fact": 10,
        "comparison": 8,
        "management": 6,
        "missing": 6,
    }
    assert len({(row["corpus"], row["question"].strip().lower()) for row in records}) == 30
    assert {row["split"] for row in records} == {"development", "holdout"}


@pytest.mark.parametrize("corpus", ["demo", "official"])
def test_french_questions_preserve_api_answers(seeded_db, request, monkeypatch, corpus):
    if corpus == "official":
        for source, data in request.getfixturevalue("official_reports"):
            import_report(seeded_db, source, data)

    @contextmanager
    def open_test_db():
        yield seeded_db

    monkeypatch.setattr(api, "api_connection", open_test_db)
    client = TestClient(api.app)
    references = {
        case["id"]: case
        for suite in ("portfolio", "expanded")
        for case in json.loads((ROOT / "eval" / f"{suite}.json").read_text(encoding="utf-8"))
    }
    pairs = [
        (pair["question"], references[pair["reference_id"]])
        for pair in json.loads((ROOT / "eval/french.json").read_text(encoding="utf-8"))
        if references[pair["reference_id"]]["corpus"] == corpus
    ]
    assert len(pairs) == (4 if corpus == "demo" else 6)
    for french, reference in pairs:
        assert parse_question(french, corpus) == parse_question(reference["question"], corpus)
        english_response = client.post(
            "/ask", json={"corpus": corpus, "question": reference["question"]}
        )
        french_response = client.post("/ask", json={"corpus": corpus, "question": french})
        assert french_response.status_code == english_response.status_code == 200
        expected = english_response.json()
        assert expected["status"] == reference["status"]
        assert french_response.json() == expected


def test_expanded_suite_covers_the_reviewed_official_reports():
    cases = json.loads((ROOT / "eval/expanded.json").read_text(encoding="utf-8"))
    assert Counter(case["kind"] for case in cases) == {
        "comparison": 6,
        "quarter_comparison": 8,
        "management": 1,
        "missing": 3,
    }
    source_ids = {label["source_id"] for case in cases for label in case["expected"]}
    manifest_ids = {source.id for source in load_sources("official")}
    assert len(manifest_ids) == 15
    assert source_ids == manifest_ids
    five_bank = next(case for case in cases if case["id"] == "expanded-cross-income-q2-q3")
    requested = parse_question(five_bank["question"], "official")
    assert len(required_evidence(five_bank, requested)) == 10
    assert sum(case["status"] == "partial" for case in cases) == 2


def test_official_report_rejects_unknown_bytes():
    with pytest.raises(ParseError, match="reviewed"):
        parse_official(load_sources("official")[0], b"unexpected PDF")


def test_official_amounts_and_isolation(seeded_db, official_reports):
    for source, data in official_reports:
        assert import_report(seeded_db, source, data) == (True, True)
        assert import_report(seeded_db, source, data) == (False, False)
    official = answer_question(seeded_db, OFFICIAL_QUESTION, corpus="official")
    assert official["status"] == "answered", official["missing"]
    assert [row["yoy_pct"] for row in official["calculations"]] == ["11.14", "-2.87"]
    assert {row["page"] for row in official["evidence"]} == {4}
    assert {row["corpus"] for row in official["evidence"]} == {"official"}
    assert answer_question(seeded_db, OFFICIAL_QUESTION)["status"] == "insufficient_evidence"
    assert answer_question(seeded_db, DEMO_QUESTION, corpus="official")["evidence"] == []
    cross_quarter = answer_question(
        seeded_db,
        "How did reported net income change for RBC from FY2025 Q2 to FY2025 Q3?",
        corpus="official",
    )
    assert cross_quarter["status"] == "answered"
    change = cross_quarter["calculations"][0]
    assert (change["delta"], change["change_pct"]) == ("1024.00", "23.33")
    assert [(row["source_id"], row["page"]) for row in cross_quarter["evidence"]] == [
        ("rbc-fy2025-q3", 5),
        ("rbc-fy2025-q2", 4),
    ]
    cases = json.loads((ROOT / "eval/expanded.json").read_text(encoding="utf-8"))
    case = next(case for case in cases if case["id"] == "expanded-rbc-baseline")
    requested = parse_question(case["question"], "official")
    label = case["expected"][0]
    claim = cross_quarter["claims"][0]
    assert claim_supported(claim, label, cross_quarter, requested)
    for key, value in [("source_id", "rbc-fy2025-q3"), ("report_period", "FY2025 Q3"), ("page", 5)]:
        tampered = deepcopy(cross_quarter)
        tampered["evidence"][1][key] = value
        assert not claim_supported(claim, label, tampered, requested)

    reviewed = {
        "FY2025 Q1": {
            "net income": [("5131", "3582", 4), ("993", "2199", 4)],
            "total revenue": [("16739", "13485", 4), ("9372", "8433", 4)],
        },
        "FY2025 Q3": {
            "net income": [("5414", "4486", 5), ("2527", "1912", 4)],
            "total revenue": [("16985", "14631", 5), ("9486", "8364", 4)],
        },
    }
    for period, metrics in reviewed.items():
        for metric, expected in metrics.items():
            question = OFFICIAL_QUESTION.replace("FY2025 Q2", period).replace("net income", metric)
            result = answer_question(seeded_db, question, corpus="official")
            assert result["status"] == "answered", result["missing"]
            returned = {row["id"]: row for row in result["evidence"]}
            for row, (current, prior, page) in zip(result["calculations"], expected, strict=True):
                assert (row["current"]["amount"], row["prior"]["amount"]) == (current, prior)
                for side in ("current", "prior"):
                    citation = returned[row[side]["evidence_id"]]
                    assert citation["institution"] == row["institution"]
                    assert citation["report_period"] == period
                    assert citation["page"] == page


@pytest.mark.parametrize(
    ("metric", "q1", "q2", "q3"),
    [
        (
            "net income",
            [
                ("5131", "3582"),
                ("993", "2199"),
                ("2793", "2824"),
                ("2138", "1292"),
                ("2171", "1728"),
            ],
            [
                ("4390", "3950"),
                ("2032", "2092"),
                ("11129", "2564"),
                ("1962", "1866"),
                ("2007", "1749"),
            ],
            [
                ("5414", "4486"),
                ("2527", "1912"),
                ("3336", "-181"),
                ("2330", "1865"),
                ("2096", "1795"),
            ],
        ),
        (
            "total revenue",
            [
                ("16739", "13485"),
                ("9372", "8433"),
                ("14049", "13714"),
                ("9266", "7672"),
                ("7281", "6221"),
            ],
            [
                ("15672", "14154"),
                ("9080", "8347"),
                ("22937", "13819"),
                ("8679", "7974"),
                ("7022", "6164"),
            ],
            [
                ("16985", "14631"),
                ("9486", "8364"),
                ("15297", "14176"),
                ("8988", "8192"),
                ("7254", "6604"),
            ],
        ),
    ],
)
def test_five_bank_comparison(seeded_db, official_reports, metric, q1, q2, q3):
    for source, data in official_reports:
        import_report(seeded_db, source, data)
    pages_by_quarter = [
        [(4, 4), (4, 4), (9, 9), (43, 43), (5, 2)],
        [(4, 4), (4, 4), (10, 10), (44, 44), (5, 2)],
        [(5, 5), (4, 4), (9, 9), (47, 47), (5, 2)],
    ]
    for quarter, (expected, pages) in enumerate(
        zip((q1, q2, q3), pages_by_quarter, strict=True), 1
    ):
        period = f"FY2025 Q{quarter}"
        question = (
            OFFICIAL_QUESTION.replace("RBC and Scotiabank", FIVE_BANKS)
            .replace("FY2025 Q2", period)
            .replace("net income", metric)
        )
        result = answer_question(seeded_db, question, corpus="official")
        assert result["status"] == "answered", result["missing"]
        assert [row["institution"] for row in result["calculations"]] == [
            "RBC",
            "Scotiabank",
            "TD",
            "BMO",
            "CIBC",
        ]
        assert [
            (row["current"]["amount"], row["prior"]["amount"]) for row in result["calculations"]
        ] == expected
        citations = {row["id"]: row for row in result["evidence"]}
        for calc, (pdf_page, printed_page) in zip(result["calculations"], pages, strict=True):
            for side in ("current", "prior"):
                citation = citations[calc[side]["evidence_id"]]
                assert citation["institution"] == calc["institution"]
                assert citation["report_period"] == period
                assert (citation["page"], citation["printed_page"]) == (pdf_page, printed_page)
        if metric == "net income" and quarter == 3:
            td = result["calculations"][2]
            assert td["delta"] == "3517.00"
            assert td["yoy_pct"] is None
            assert "positive prior value" in td["note"]

        if metric == "net income":
            management = DEMO_MANAGEMENT.replace("Maple Bank and Harbour Bank", FIVE_BANKS).replace(
                "FY2025 Q2", period
            )
            result = answer_question(seeded_db, management, corpus="official")
            assert result["status"] == "partial"
            assert {claim["institution"] for claim in result["claims"]} == {
                "RBC",
                "Scotiabank",
                "TD",
                "BMO",
            }
            assert result["missing"][0]["institution"] == "CIBC"
            assert result["missing"][0]["needed"].startswith("Reviewed management discussion")


def test_api_asks_and_resolves_active_demo_evidence(seeded_db, monkeypatch):
    @contextmanager
    def open_test_db():
        yield seeded_db

    monkeypatch.setattr(api, "api_connection", open_test_db)
    client = TestClient(api.app)
    reports = client.get("/documents").json()
    assert len(reports) == 2
    assert all(report["pdf_url"] == f"/documents/{report['id']}/pdf" for report in reports)
    assert client.get("/documents?corpus=official").json() == []
    answer = client.post("/ask", json={"question": DEMO_QUESTION}).json()
    assert answer["status"] == "answered"
    item = answer["evidence"][0]
    citation_url = f"/evidence/{item['id']}"
    assert client.get(citation_url).json()["pdf_url"].endswith("#page=1")
    assert client.get(f"{citation_url}?corpus=official").status_code == 404
    assert client.get(item["pdf_url"].split("#")[0]).content.startswith(b"%PDF")
    assert client.post("/ask", json={"question": "  "}).status_code == 422


def test_generation_rejects_an_unsupported_claim(seeded_db):
    class InventedQuote:
        def select_quote(self, excerpt):
            return "Management attributed the change to fraud.", {
                "model": "test",
                "input_tokens": 7,
            }

    result = answer_question(seeded_db, DEMO_MANAGEMENT, generator=InventedQuote())
    assert result["status"] == "answered"
    assert result["generation"] == "template-fallback"
    assert all("fraud" not in claim["text"] for claim in result["claims"])


def test_generation_accepts_a_supported_source_sentence(seeded_db):
    class SelectFullSentence:
        def select_quote(self, excerpt):
            return excerpt, {"model": "test", "input_tokens": 40, "output_tokens": 25}

    result = answer_question(seeded_db, DEMO_MANAGEMENT, generator=SelectFullSentence())
    assert result["status"] == "answered"
    assert result["generation"] == "model-selected-quote"
    assert all(claim["evidence_ids"] for claim in result["claims"])


def test_management_evaluation_measures_quotes_fallbacks_and_reported_usage(seeded_db, monkeypatch):
    calls = []

    def reply(request):
        message = json.loads(request.content)["messages"][1]["content"]
        excerpt = json.loads(message)["excerpt"]
        calls.append(excerpt)
        if len(calls) == 3:
            return httpx.Response(503)
        quote = (
            "Management attributed the change to an invented reason."
            if len(calls) == 2
            else excerpt
        )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps({"quote": quote})}}],
                "usage": {"prompt_tokens": 48, "completion_tokens": 20} if len(calls) < 3 else {},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        monkeypatch.setattr(httpx, "post", client.post)
        model = evaluate_portfolio(
            seeded_db,
            "demo",
            "all",
            "keyword",
            None,
            None,
            ExtractiveModel("http://localhost/v1/chat/completions", "test"),
            management_only=True,
        )
    template = evaluate_portfolio(
        seeded_db, "demo", "all", "keyword", None, None, management_only=True
    )

    for result in (template, model):
        assert result["question_scope"] == "management"
        assert result["expected_status"] == {"passed": 4, "total": 4}
        assert result["citation_support"] == {"passed": 4, "total": 4}
        assert result["missing_evidence"]["passed"] == 1
        assert result["missing_evidence"]["total"] == 1

    assert len(calls) == 4
    metrics = model["generation_metrics"]
    assert metrics["model_requests"] == 4
    assert metrics["returned_model_quotes"] == 2
    assert metrics["returned_template_fallbacks"] == 2
    assert metrics["fallback_rate"] == 0.5
    assert metrics["model_quote_support"] == {"passed": 2, "total": 2}
    assert metrics["reported_token_usage"] == {
        "input_tokens": {"reported_requests": 2, "total": 96},
        "output_tokens": {"reported_requests": 2, "total": 40},
    }
    assert metrics["model_request_ms"]["p95"] >= metrics["model_request_ms"]["p50"] >= 0
    assert model["external_inference_cost"] is None
    assert template["generation_metrics"]["model_requests"] == 0
    assert template["generation_metrics"]["returned_template_quotes"] == 4
    assert template["external_inference_cost"] == 0


@pytest.mark.parametrize("change", ["wrong_amount", "wrong_currency", "mixed_entity"])
def test_evaluation_checks_the_claim_and_its_citation(seeded_db, change):
    answer = answer_question(seeded_db, DEMO_QUESTION)
    claim = answer["claims"][0]
    label = {
        "institution": "Maple Bank",
        "page": 1,
        "current": "1200",
        "prior": "1000",
        "delta": "200.00",
        "yoy_pct": "20.00",
    }
    request = parse_question(DEMO_QUESTION)
    assert claim_supported(claim, label, answer, request)
    if change == "wrong_amount":
        answer["calculations"][0]["current"]["amount"] = str(Decimal("1210"))
    elif change == "wrong_currency":
        answer["calculations"][0]["currency"] = "USD"
    else:
        claim["evidence_ids"] = answer["claims"][1]["evidence_ids"]
    assert not claim_supported(claim, label, answer, request)

import json
from dataclasses import replace
from datetime import date
from uuid import uuid4

import pymupdf
import pytest

from financial_agent import __main__ as cli
from financial_agent.embeddings import ModelUnavailable
from financial_agent.models import ROOT
from financial_agent.storage import import_report
from financial_agent.workflow import (
    DEMO_MANAGEMENT,
    DEMO_QUESTION,
    CitationError,
    UnsupportedQuestion,
    answer_question,
    export_evidence,
    parse_question,
)
from fixtures.generate import DATA, generate


@pytest.mark.parametrize(
    ("question", "metric"),
    [
        (DEMO_QUESTION, "net_income"),
        (DEMO_QUESTION.replace("reported net income", "total revenue"), "total_revenue"),
    ],
)
def test_comparison_links_each_fact_and_matches_gold(seeded_db, question, metric, tmp_path):
    expected = json.loads((ROOT / "fixtures/expected.json").read_text(encoding="utf-8"))
    result = answer_question(seeded_db, question)
    assert result["status"] == "answered", result["missing"]
    assert not result["missing"]
    evidence = {item["id"]: item for item in result["evidence"]}
    for claim in result["claims"]:
        bank = claim["institution"]
        gold = expected[bank][metric]
        change = result["calculations"][claim["calculation_index"]]
        assert change["currency"] == "CAD" and change["unit"] == "millions"
        assert (change["delta"], change["yoy_pct"]) == (gold["delta"], gold["yoy_pct"])
        for key, eid in zip(("current", "prior"), claim["evidence_ids"], strict=True):
            assert change[key]["evidence_id"] == eid
            assert change[key]["amount"] == gold[key]
            assert change[key]["fact_id"]
            assert evidence[eid]["page"] == gold["page"]

    target = tmp_path / "citation.pdf"
    shown = export_evidence(seeded_db, next(iter(evidence)), target)
    assert shown["pdf_uri"].endswith(f"#page={shown['page']}")
    with pymupdf.open(target) as pdf:
        assert shown["title"] in pdf[shown["page"] - 1].get_text()


@pytest.mark.parametrize(
    "question",
    [
        DEMO_MANAGEMENT,
        "What did management say drove the change in reported net income "
        "for Maple Bank and Harbour Bank in FY2025 Q2?",
        "How did management explain the change in reported net income "
        "for Maple Bank and Harbour Bank in FY2025 Q2?",
    ],
)
def test_management_comes_from_cited_pages(seeded_db, question):
    reply = answer_question(seeded_db, question)
    assert reply["status"] == "answered", reply["missing"]
    assert not reply["calculations"]
    evidence = {row["id"]: row for row in reply["evidence"]}
    assert len(reply["claims"]) == 2
    for claim in reply["claims"]:
        row = evidence[claim["evidence_ids"][0]]
        assert row["body"] == claim["text"]
        assert row["page"] == 2
        assert row["institution"] == claim["institution"]


@pytest.mark.parametrize(
    "question",
    [
        "Quel était le bénéfice net déclaré pour RBC au T5 2025 ?",
        "Quel était le bénéfice net ajusté pour RBC au T2 2025 ?",
        "Comment le bénéfice net déclaré a-t-il évolué pour RBC du T3 2025 au T2 2025 ?",
        "Quel sera le bénéfice net déclaré pour RBC au T2 2025 ?",
    ],
)
def test_french_questions_reject_unsupported_scope(question):
    with pytest.raises(UnsupportedQuestion):
        parse_question(question, "official")


def test_missing_quarter_and_partial_answer(seeded_db):
    missing = answer_question(seeded_db, DEMO_QUESTION.replace("FY2025 Q2", "FY2026 Q4"))
    assert missing["status"] == "insufficient_evidence"
    assert not missing["claims"] and not missing["evidence"]
    assert {item["institution"] for item in missing["missing"]} == {"Maple Bank", "Harbour Bank"}
    assert all(
        item["required_periods"] == ["FY2026 Q4", "FY2025 Q4"] for item in missing["missing"]
    )

    partial = answer_question(seeded_db, DEMO_QUESTION.replace("Maple Bank", "Cedar Bank"))
    assert partial["status"] == "partial"
    assert partial["missing"][0]["institution"] == "Cedar Bank"
    assert partial["claims"][0]["institution"] == "Harbour Bank"


@pytest.mark.parametrize("tampering", ["incorrect_page", "incorrect_amount"])
def test_invalid_citation_fails_closed(seeded_db, tampering):
    if tampering == "incorrect_page":
        seeded_db.execute("UPDATE evidence SET page = 2 WHERE page = 1")
    else:
        seeded_db.execute("UPDATE facts SET amount = amount + 1 WHERE metric = 'net_income'")
    result = answer_question(seeded_db, DEMO_QUESTION)
    assert result["status"] == "error"
    assert not result["claims"] and not result["calculations"] and not result["evidence"]


def test_report_replacement_rejects_old_citation(seeded_db, demo_reports, tmp_path):
    before = answer_question(seeded_db, DEMO_QUESTION)
    evidence_id = before["claims"][0]["evidence_ids"][0]
    source, data = demo_reports[0]
    with pymupdf.open(stream=data) as pdf:
        pdf.set_metadata({"title": "Second file version"})
        import_report(seeded_db, source, pdf.tobytes())
    with pytest.raises(CitationError, match="active report"):
        export_evidence(seeded_db, evidence_id, tmp_path / "old.pdf")
    with pytest.raises(CitationError, match="active report"):
        export_evidence(seeded_db, uuid4(), tmp_path / "unknown.pdf")
    assert answer_question(seeded_db, DEMO_QUESTION)["status"] == "answered"


def test_competing_reports_are_ambiguous(seeded_db, demo_reports):
    source, data = demo_reports[0]
    import_report(seeded_db, replace(source, id="second-maple-source"), data)
    result = answer_question(seeded_db, DEMO_QUESTION)
    assert result["status"] == "partial"
    assert result["missing"][0]["institution"] == source.institution
    assert "competing facts" in result["missing"][0]["reason"]


def _first_quarter(source):
    return replace(
        source,
        id=source.id.replace("q2", "q1"),
        period="FY2025 Q1",
        quarter_end=date(2025, 1, 31),
        report_date=date(2025, 2, 25),
        title=f"{source.institution} First Quarter 2025 Report",
    )


@pytest.mark.parametrize("disclosure", ["matching", "conflicting", "restated"])
def test_cross_quarter_reconciles_repeated_disclosures(
    seeded_db, demo_reports, tmp_path, monkeypatch, disclosure
):
    original, _ = demo_reports[0]
    baseline = _first_quarter(original)
    harbour = _first_quarter(demo_reports[1][0])
    path = tmp_path / "harbour.pdf"
    generate(harbour, path)
    import_report(seeded_db, harbour, path.read_bytes())
    path = tmp_path / "baseline.pdf"
    monkeypatch.setitem(DATA[original.institution], "income", ("1,100", "950", "1,100"))
    generate(baseline, path)
    import_report(seeded_db, baseline, path.read_bytes())
    duplicate = replace(
        baseline,
        id="maple-fy2026-q1",
        period="FY2026 Q1",
        quarter_end=date(2026, 1, 31),
        report_date=date(2026, 2, 25),
        title="Maple Bank First Quarter 2026 Report",
    )
    path = tmp_path / "later-disclosure.pdf"
    amount = "1,075" if disclosure == "conflicting" else "1,100"
    monkeypatch.setitem(DATA[original.institution], "income", ("1,300", amount, "1,300"))
    generate(duplicate, path)
    data = path.read_bytes()
    if disclosure == "restated":
        with pymupdf.open(path) as pdf:
            page = pdf[0]
            column = "FY2025 Q1 Quarter"
            rect = page.search_for(column)[0]
            page.add_redact_annot(rect, fill=False)
            page.apply_redactions(graphics=0)
            page.insert_text((rect.x0, rect.y1 - 2), column + " (restated)", fontsize=7)
            data = pdf.tobytes()
    import_report(seeded_db, duplicate, data)

    question = (
        "How did reported net income change for Maple Bank and Harbour Bank "
        "from FY2025 Q1 to FY2025 Q2?"
    )
    result = answer_question(seeded_db, question)
    maple_sources = {
        row["id"]: row["source_id"]
        for row in result["evidence"]
        if row["institution"] == "Maple Bank"
    }
    if disclosure == "matching":
        assert result["status"] == "answered"
        assert set(maple_sources.values()) == {baseline.id, original.id}
        assert len(result["calculations"]) == 2
        row = result["calculations"][0]
        assert (row["comparison_type"], row["delta"], row["change_pct"]) == (
            "cross_quarter",
            "100.00",
            "9.09",
        )
        assert "yoy_pct" not in row
    else:
        assert result["status"] == "partial"
        assert [row["institution"] for row in result["calculations"]] == ["Harbour Bank"]
        (issue,) = result["missing"]
        assert issue["institution"] == "Maple Bank"
        assert issue["report_period"] == "FY2025 Q1"
        assert issue["required_periods"] == ["FY2025 Q1"]
        assert {maple_sources[eid] for eid in issue["evidence_ids"]} == {baseline.id, duplicate.id}
        assert ("disagree" if disclosure == "conflicting" else "restated") in issue["reason"]


@pytest.mark.parametrize("scenario", ["zero", "negative", "ytd_only", "currency"])
def test_cross_quarter_input_edges(seeded_db, demo_reports, tmp_path, monkeypatch, scenario):
    maple, harbour = [_first_quarter(source) for source, _ in demo_reports]
    path = tmp_path / "harbour.pdf"
    generate(harbour, path)
    import_report(seeded_db, harbour, path.read_bytes())

    quarter = {"zero": "0", "negative": "(50)", "ytd_only": "-", "currency": "1,100"}
    monkeypatch.setitem(DATA[maple.institution], "income", (quarter[scenario], "950", "9,999"))
    path = tmp_path / "maple.pdf"
    generate(maple, path)
    data = path.read_bytes()
    if scenario == "currency":
        with pymupdf.open(path) as pdf:
            page = pdf[0]
            rect = page.search_for("CAD millions")[0]
            page.add_redact_annot(rect, fill=False)
            page.apply_redactions(graphics=0)
            page.insert_text((rect.x0, rect.y1 - 2), "USD millions", fontsize=9)
            data = pdf.tobytes()
    import_report(seeded_db, maple, data)

    result = answer_question(
        seeded_db,
        "How did reported net income change for Maple Bank and Harbour Bank "
        "from FY2025 Q1 to FY2025 Q2?",
    )
    if scenario in {"zero", "negative"}:
        assert result["status"] == "answered"
        row = result["calculations"][0]
        assert row["institution"] == "Maple Bank"
        assert row["delta"] == ("1200.00" if scenario == "zero" else "1250.00")
        assert row["change_pct"] is None
        assert "positive baseline" in row["note"]
    else:
        assert result["status"] == "partial"
        assert [row["institution"] for row in result["calculations"]] == ["Harbour Bank"]
        (issue,) = result["missing"]
        assert issue["institution"] == "Maple Bank"
        evidence = {row["id"]: row for row in result["evidence"]}
        cited = [evidence[eid] for eid in issue["evidence_ids"]]
        if scenario == "ytd_only":
            assert issue["report_period"] == "FY2025 Q1"
            assert "no numeric quarterly value" in issue["reason"]
            assert [row["location"]["raw_value"] for row in cited] == ["-"]
        else:
            assert issue["required_periods"] == ["FY2025 Q2", "FY2025 Q1"]
            assert "currency" in issue["reason"]
            assert [row["location"]["currency"] for row in cited] == ["CAD", "USD"]


def test_cross_quarter_requires_an_original_baseline(seeded_db):
    question = "How did reported net income change for Maple Bank from FY2024 Q2 to FY2025 Q2?"
    result = answer_question(seeded_db, question)
    assert result["status"] == "insufficient_evidence"
    assert result["missing"][0]["report_period"] == "FY2024 Q2"
    assert not result["calculations"]
    reversed_question = question.replace("FY2024 Q2 to FY2025 Q2", "FY2025 Q2 to FY2024 Q2")
    reversed_result = answer_question(seeded_db, reversed_question)
    assert "earlier baseline quarter" in reversed_result["missing"][0]["reason"]


def test_cli_falls_back_when_model_is_unavailable(monkeypatch):
    def unavailable(**kwargs):
        raise ModelUnavailable("Missing cached model.")

    monkeypatch.setattr(cli, "MiniLM", unavailable)
    assert cli.select_mode("hybrid", False) == ("keyword", None, "Missing cached model.")

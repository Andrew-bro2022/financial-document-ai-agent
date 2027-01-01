from dataclasses import replace
from decimal import Decimal

import pymupdf
import pytest

from financial_agent.ingest import ParseError, parse_amount, parse_report, validate_report
from financial_agent.models import load_sources
from fixtures.generate import generate


@pytest.fixture(params=load_sources(), ids=lambda source: source.id)
def fixture_pdf(tmp_path, request):
    source = request.param
    path = tmp_path / source.file
    generate(source, path)
    return source, path


def test_reports_are_reproducible_and_preserve_table_geometry(fixture_pdf):
    source, path = fixture_pdf
    original = path.read_bytes()
    generate(source, path)
    assert original == path.read_bytes()
    report = parse_report(source, original)
    validate_report(report)
    assert report == parse_report(source, original)
    assert len(report.facts) == 12
    assert any(f.period == "FY2024 Q2" for f in report.facts)
    assert any(f.basis == "adjusted" and f.window == "ytd" for f in report.facts)
    continuation = next(e for e in report.evidence if e.row_label == "Reported total revenue")
    assert continuation.page == 2
    assert continuation.printed_page == 5
    assert continuation.header_page == (1 if source.institution == "Maple Bank" else 2)
    assert continuation.currency == "CAD"
    assert continuation.unit == "millions"
    assert continuation.row_bbox and continuation.header_bbox
    assert next(e for e in report.evidence if e.kind == "management").page == 2


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("(1,234.50)", Decimal("-1234.50")),
        ("−100", Decimal("-100")),
        ("—", None),
        ("-", None),
        ("", None),
        ("0", Decimal("0")),
    ],
)
def test_amount(text, value):
    assert parse_amount(text) == value


def test_invalid_amount():
    with pytest.raises(ParseError, match="Invalid financial amount"):
        parse_amount("1,23")


def test_wrong_manifest_period(fixture_pdf):
    source, path = fixture_pdf
    with pytest.raises(ParseError, match="metadata disagrees"):
        parse_report(replace(source, period="FY2025 Q3"), path.read_bytes())


def test_empty_page_is_flagged_and_incomplete_version_cannot_publish(fixture_pdf):
    source, path = fixture_pdf
    with pymupdf.open(path) as pdf:
        pdf.delete_page(1)
        pdf.new_page()
        parsed = parse_report(source, pdf.tobytes())
    assert parsed.document.scan_pages == (2,)
    with pytest.raises(ParseError, match="scan pages"):
        validate_report(parsed)


def test_restated_comparative_is_flagged(fixture_pdf):
    source, path = fixture_pdf
    with pymupdf.open(path) as pdf:
        column = "FY2024 Q2 Quarter"
        for p in pdf:
            for rect in p.search_for(column):
                p.add_redact_annot(rect, fill=False)
                p.apply_redactions(graphics=0)
                p.insert_text((rect.x0, rect.y1 - 2), column + " (restated)", fontsize=7)
        parsed = parse_report(source, pdf.tobytes())
    assert all(f.restated == (f.period == "FY2024 Q2") for f in parsed.facts)

"""Parse the declared fixture layout and retain cell and header provenance."""

import re
from decimal import Decimal
from hashlib import sha256

import pymupdf

from .models import (
    METRICS,
    PARSER_VERSION,
    PERIOD,
    Document,
    Evidence,
    Fact,
    ParsedReport,
    Source,
    previous_year,
    stable_id,
)

COLUMN = re.compile(r"(FY\d{4} Q[1-4]) (Quarter|YTD)( \(restated\))?", re.I)
ROW = re.compile(r"(Reported|Adjusted) (net income|total revenue)( \(restated\))?", re.I)
NUMBER = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")
UNITS = re.compile(r"([A-Z]{3}) (millions|thousands)")
MANAGEMENT = re.compile(r"^Management discussion: Reported (net income|total revenue)$", re.M)


class ParseError(ValueError):
    pass


def parse_amount(raw: str) -> Decimal | None:
    value = raw.strip()
    if value in {"", "-", "–", "—"}:
        return None
    parenthesized = value.startswith("(") and value.endswith(")")
    negative = parenthesized or value.startswith(("-", "−"))
    digits = value[1:-1] if parenthesized else value.removeprefix("-").removeprefix("−")
    if NUMBER.fullmatch(digits) is None:
        raise ParseError(f"Invalid financial amount: {raw!r}")
    amount = Decimal(digits.replace(",", ""))
    return amount.copy_negate() if negative else amount


def parse_report(source: Source, pdf_bytes: bytes) -> ParsedReport:
    if not PERIOD.fullmatch(source.period) or source.report_date < source.quarter_end:
        raise ParseError("Invalid fiscal period or report dates in the source manifest")
    digest = sha256(pdf_bytes).hexdigest()
    document_id = stable_id(source.id, digest, PARSER_VERSION)
    evidence = []
    facts = []
    scan_pages = []
    header = None
    fact_keys = set()
    required_fields = {
        source.title,
        f"Fiscal period: {source.period}",
        f"Quarter ended: {source.quarter_end.isoformat()}",
        f"Report date: {source.report_date.isoformat()}",
    }
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as pdf:
        for page_number, page in enumerate(pdf, start=1):
            lines = set(page.get_text().splitlines())
            if not any(line.strip() for line in lines):
                scan_pages.append(page_number)
                header = None
                continue
            if not required_fields <= lines:
                raise ParseError(
                    f"Report metadata disagrees with the manifest on page {page_number}"
                )
            printed = re.search(r"^Printed page: (\d+)$", page.get_text(), re.M)
            if printed is None:
                raise ParseError(f"Missing printed page label on page {page_number}")
            printed_page = int(printed[1])

            prior_header, header = header, None
            for table in page.find_tables().tables:
                intro = page.get_text(clip=(0, 0, page.rect.width, table.bbox[1])).splitlines()
                continued = "Consolidated results (continued)" in intro
                if not continued and "Consolidated results" not in intro:
                    continue
                rows = table.extract()
                units = UNITS.fullmatch(rows[0][0] or "")
                start = 0
                if units:
                    if any(cell is None for cell in table.rows[0].cells):
                        raise ParseError(f"Table header has merged cells on page {page_number}")
                    columns = [COLUMN.fullmatch(label or "") for label in rows[0][1:]]
                    expected = {
                        (source.period, "quarter"),
                        (previous_year(source.period), "quarter"),
                        (source.period, "ytd"),
                    }
                    actual = {
                        (column[1].upper(), column[2].lower()) for column in columns if column
                    }
                    if len(columns) != len(expected) or any(c is None for c in columns):
                        raise ParseError(f"Invalid fiscal columns on page {page_number}")
                    if actual != expected:
                        raise ParseError(f"Unexpected fiscal columns on page {page_number}")
                    new_header = (
                        page_number,
                        rows[0],
                        table.rows[0].cells,
                        columns,
                        units.groups(),
                    )
                    if continued and prior_header and rows[0] != prior_header[1]:
                        raise ParseError(f"Continuation header disagrees on page {page_number}")
                    header, start = new_header, 1
                elif continued and prior_header:
                    header = prior_header
                else:
                    raise ParseError(f"No usable table header on page {page_number}")

                header_page, labels, header_cells, columns, (currency, unit) = header
                for row_idx, values in enumerate(rows[start:], start=start):
                    label = values[0] or ""
                    match = ROW.fullmatch(label)
                    if match is None:
                        continue
                    if len(values) != len(labels) or any(
                        cell is None for cell in table.rows[row_idx].cells
                    ):
                        raise ParseError(f"Broken table row on page {page_number}")
                    basis, metric_name, row_restated = match.groups()
                    basis = basis.lower()
                    metric = next(
                        key for key, name in METRICS.items() if name == metric_name.lower()
                    )
                    for col_idx, column in enumerate(columns, start=1):
                        period, window, col_restated = column.groups()
                        period, window = period.upper(), window.lower()
                        key = (metric, basis, period, window)
                        if key in fact_keys:
                            raise ParseError(f"Conflicting or duplicate fact for {key}")
                        fact_keys.add(key)
                        raw = values[col_idx] or ""
                        evidence_id = stable_id(document_id, "cell", *key)
                        evidence.append(
                            Evidence(
                                id=evidence_id,
                                page=page_number,
                                printed_page=printed_page,
                                bbox=tuple(table.rows[row_idx].cells[col_idx]),
                                text=f"Consolidated results | {label} | {labels[col_idx]} | "
                                f"{currency} {unit} | {raw or '[blank]'}",
                                kind="table_cell",
                                metric=metric,
                                basis=basis,
                                row_label=label,
                                column_label=labels[col_idx],
                                currency=currency,
                                unit=unit,
                                header_page=header_page,
                                header_bbox=tuple(header_cells[col_idx]),
                                row_bbox=tuple(table.rows[row_idx].cells[0]),
                                raw_value=raw,
                            )
                        )
                        facts.append(
                            Fact(
                                id=stable_id(evidence_id, "fact"),
                                evidence_id=evidence_id,
                                metric=metric,
                                basis=basis,
                                scope="consolidated",
                                period=period,
                                window=window,
                                value=parse_amount(raw),
                                restated=bool(row_restated or col_restated),
                            )
                        )

            headings = [m for line in lines if (m := MANAGEMENT.fullmatch(line))]
            for heading in headings:
                name = heading[1]
                metric = next(key for key, label in METRICS.items() if label == name)
                heading_rect = page.search_for(heading[0])[0]
                discussion_top = heading_rect.y1
                for block in page.get_text("blocks", sort=True):
                    raw_text = block[4].strip()
                    if block[1] < discussion_top or not raw_text.startswith(
                        "Management attributed "
                    ):
                        continue
                    evidence.append(
                        Evidence(
                            id=stable_id(document_id, "management", page_number, metric),
                            page=page_number,
                            printed_page=printed_page,
                            bbox=tuple(block[:4]),
                            text=" ".join(raw_text.split()),
                            kind="management",
                            metric=metric,
                            basis="reported",
                        )
                    )
                    break

        return ParsedReport(
            Document(document_id, source, digest, PARSER_VERSION, len(pdf), tuple(scan_pages)),
            tuple(evidence),
            tuple(facts),
            pdf_bytes,
        )


def validate_report(report: ParsedReport) -> None:
    """Check required facts and provenance before publication."""
    doc = report.document
    evidence = {item.id: item for item in report.evidence}
    required = {
        (metric, period)
        for metric in METRICS
        for period in (doc.source.period, previous_year(doc.source.period))
    }
    available = {
        (fact.metric, fact.period)
        for fact in report.facts
        if fact.basis == "reported" and fact.window == "quarter" and fact.scope == "consolidated"
    }
    if required - available:
        raise ParseError(
            f"Report is missing required periods or metrics; scan pages: {doc.scan_pages}"
        )
    if len(evidence) != len(report.evidence):
        raise ParseError("Duplicate evidence ID")
    for item in evidence.values():
        if not (0 < item.page <= doc.page_count) or item.page in doc.scan_pages:
            raise ParseError(f"Invalid physical evidence page: {item.page}")
        if item.header_page is not None and not 0 < item.header_page <= doc.page_count:
            raise ParseError(f"Invalid table header page: {item.header_page}")
    for fact in report.facts:
        item = evidence.get(fact.evidence_id)
        if (
            item is None
            or (item.kind, item.metric, item.basis)
            != (
                "table_cell",
                fact.metric,
                fact.basis,
            )
            or not (item.currency and item.unit and item.row_bbox and item.header_bbox)
        ):
            raise ParseError("Fact is missing matching table provenance")

"""Extract reviewed evidence zones from pinned official PDF editions."""

import re
from dataclasses import dataclass
from datetime import date
from hashlib import sha256

import pymupdf

from .ingest import ParseError, parse_amount
from .models import BBox, Document, Evidence, Fact, ParsedReport, Source, previous_year, stable_id

PARSER = "reviewed-official-layout-v1"
LABELS = {"net_income": "Net income", "total_revenue": "Total revenue"}
MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


@dataclass(frozen=True)
class Profile:
    headings: tuple[BBox, BBox]
    rows: dict[str, tuple[BBox, BBox, BBox]]
    printed_bbox: BBox
    management_page: int | None
    management_footer: BBox | None
    management_bbox: BBox | None
    table_anchor: str
    table_page: int = 4
    table_printed_page: int | None = None
    net_income_label: str = "Net income"


PROFILES = {
    "td-fy2025-q1": Profile(
        headings=((410, 73, 455, 93), (522, 73, 564, 93)),
        rows={
            "net_income": ((35, 197, 141, 208), (431, 197, 455, 208), (540, 197, 564, 208)),
            "total_revenue": ((35, 113, 86, 124), (427, 113, 455, 124), (536, 113, 564, 124)),
        },
        printed_bbox=(556, 768, 578, 779),
        management_page=12,
        management_footer=(552, 768, 578, 779),
        management_bbox=(35, 473, 579, 524),
        table_anchor="TABLE 2: OPERATING RESULTS",
        table_page=9,
        net_income_label="Net income (loss) – reported",
    ),
    "td-fy2025-q3": Profile(
        headings=((314, 243, 343, 263), (426, 243, 453, 263)),
        rows={
            "net_income": ((35, 367, 139, 378), (321, 367, 343, 378), (432, 367, 453, 378)),
            "total_revenue": ((35, 283, 84, 294), (317, 283, 343, 294), (427, 283, 453, 294)),
        },
        printed_bbox=(556, 755, 579, 764),
        management_page=12,
        management_footer=(552, 755, 579, 764),
        management_bbox=(35, 487, 570, 537),
        table_anchor="TABLE 2: OPERATING RESULTS",
        table_page=9,
        net_income_label="Net income (loss) – reported",
    ),
    "bmo-fy2025-q1": Profile(
        headings=((456, 105, 491, 124), (544, 105, 577, 124)),
        rows={
            "net_income": ((37, 537, 76, 548), (468, 537, 491, 548), (555, 537, 577, 548)),
            "total_revenue": ((37, 400, 85, 411), (468, 400, 491, 411), (555, 400, 577, 411)),
        },
        printed_bbox=(568, 772, 578, 781),
        management_page=11,
        management_footer=(570, 770, 579, 780),
        management_bbox=(35, 526, 557, 562),
        table_anchor="Consolidated Statement of Income",
        table_page=43,
    ),
    "bmo-fy2025-q3": Profile(
        headings=((381, 105, 406, 124), (468, 105, 491, 124)),
        rows={
            "net_income": ((37, 537, 76, 548), (382, 537, 405, 548), (469, 537, 491, 548)),
            "total_revenue": ((37, 400, 85, 411), (382, 400, 405, 411), (469, 400, 491, 411)),
        },
        printed_bbox=(568, 772, 578, 781),
        management_page=12,
        management_footer=(35, 770, 165, 780),
        management_bbox=(35, 522, 566, 558),
        table_anchor="Consolidated Statement of Income",
        table_page=47,
    ),
    "cibc-fy2025-q1": Profile(
        headings=((420, 83, 449, 100), (542, 83, 570, 100)),
        rows={
            "net_income": ((32, 171, 72, 181), (426, 171, 449, 181), (548, 171, 570, 181)),
            "total_revenue": ((32, 127, 79, 137), (426, 127, 449, 137), (548, 127, 570, 137)),
        },
        printed_bbox=(32, 762, 152, 772),
        management_page=None,
        management_footer=None,
        management_bbox=None,
        table_anchor="First quarter financial highlights",
        table_page=5,
        table_printed_page=2,
    ),
    "cibc-fy2025-q3": Profile(
        headings=((292, 101, 319, 119), (415, 101, 441, 119)),
        rows={
            "net_income": ((32, 191, 72, 200), (296, 191, 319, 200), (418, 191, 441, 200)),
            "total_revenue": ((32, 146, 79, 155), (296, 146, 319, 155), (418, 146, 441, 155)),
        },
        printed_bbox=(32, 760, 41, 773),
        management_page=None,
        management_footer=None,
        management_bbox=None,
        table_anchor="Third quarter financial highlights",
        table_page=5,
        table_printed_page=2,
    ),
    "td-fy2025-q2": Profile(
        headings=((313, 204, 345, 223), (424, 204, 455, 223)),
        rows={
            "net_income": ((35, 327, 119, 338), (317, 327, 345, 338), (430, 327, 455, 338)),
            "total_revenue": ((35, 243, 86, 254), (317, 243, 345, 254), (426, 243, 455, 254)),
        },
        printed_bbox=(552, 768, 578, 779),
        management_page=1,
        management_footer=(556, 768, 578, 779),
        management_bbox=(35, 428, 571, 457),
        table_anchor="TABLE 2: OPERATING RESULTS",
        table_page=10,
        net_income_label="Net income – reported",
    ),
    "bmo-fy2025-q2": Profile(
        headings=((378, 105, 406, 124), (465, 105, 491, 124)),
        rows={
            "net_income": ((37, 537, 76, 548), (382, 537, 405, 548), (469, 537, 491, 548)),
            "total_revenue": ((37, 400, 85, 411), (382, 400, 405, 411), (469, 400, 491, 411)),
        },
        printed_bbox=(35, 772, 170, 781),
        management_page=12,
        management_footer=(35, 770, 170, 780),
        management_bbox=(35, 540, 575, 597),
        table_anchor="Consolidated Statement of Income",
        table_page=44,
    ),
    "cibc-fy2025-q2": Profile(
        headings=((290, 101, 319, 119), (413, 101, 441, 119)),
        rows={
            "net_income": ((32, 190, 72, 199), (296, 190, 319, 199), (418, 190, 441, 199)),
            "total_revenue": ((32, 146, 79, 155), (296, 146, 319, 155), (418, 146, 441, 155)),
        },
        printed_bbox=(32, 762, 152, 772),
        management_page=None,
        management_footer=None,
        management_bbox=None,
        table_anchor="Second quarter financial highlights",
        table_page=5,
        table_printed_page=2,
    ),
    "rbc-fy2025-q1": Profile(
        headings=((319, 74, 354, 94), (429, 74, 461, 94)),
        rows={
            "net_income": ((36, 130, 84, 141), (327, 130, 354, 141), (438, 130, 463, 141)),
            "total_revenue": ((44, 95, 99, 105), (323, 94, 354, 105), (433, 94, 463, 105)),
        },
        printed_bbox=(36, 17, 195, 27),
        management_page=7,
        management_footer=(560, 17, 569, 27),
        management_bbox=(24, 148, 566, 192),
        table_anchor="Selected financial and other highlights",
    ),
    "rbc-fy2025-q2": Profile(
        headings=((317, 74, 354, 94), (426, 72, 461, 94)),
        rows={
            "net_income": ((36, 130, 84, 141), (327, 130, 354, 141), (437, 130, 463, 141)),
            "total_revenue": ((44, 95, 99, 105), (322, 94, 354, 105), (433, 94, 461, 105)),
        },
        printed_bbox=(36, 17, 194, 27),
        management_page=8,
        management_footer=(36, 17, 194, 27),
        management_bbox=(36, 148, 573, 202),
        table_anchor="Selected financial and other highlights",
    ),
    "scotiabank-fy2025-q2": Profile(
        headings=((309, 99, 342, 117), (420, 99, 452, 117)),
        rows={
            "net_income": ((41, 171, 84, 181), (317, 171, 342, 181), (426, 171, 452, 181)),
            "total_revenue": ((41, 141, 92, 151), (317, 141, 342, 151), (426, 141, 452, 151)),
        },
        printed_bbox=(41, 757, 224, 768),
        management_page=18,
        management_footer=(41, 757, 224, 768),
        management_bbox=(41, 608, 557, 627),
        table_anchor="T1 Financial highlights",
    ),
    "rbc-fy2025-q3": Profile(
        headings=((317, 73, 340, 92), (426, 73, 450, 92)),
        rows={
            "net_income": ((24, 128, 72, 139), (314, 128, 340, 139), (424, 128, 452, 139)),
            "total_revenue": ((32, 93, 87, 103), (309, 93, 340, 103), (420, 93, 453, 103)),
        },
        printed_bbox=(561, 17, 569, 27),
        management_page=8,
        management_footer=(36, 17, 186, 27),
        management_bbox=(36, 157, 550, 179),
        table_anchor="Selected financial and other highlights",
        table_page=5,
    ),
    "scotiabank-fy2025-q1": Profile(
        headings=((406, 91, 449, 110), (517, 91, 559, 110)),
        rows={
            "net_income": ((36, 167, 80, 176), (430, 167, 449, 176), (533, 167, 559, 176)),
            "total_revenue": ((36, 135, 88, 145), (423, 135, 449, 145), (533, 135, 559, 145)),
        },
        printed_bbox=(36, 753, 201, 764),
        management_page=16,
        management_footer=(36, 753, 204, 764),
        management_bbox=(36, 105, 550, 132),
        table_anchor="T1 Financial highlights",
    ),
    "scotiabank-fy2025-q3": Profile(
        headings=((314, 97, 343, 116), (422, 97, 450, 116)),
        rows={
            "net_income": ((36, 172, 80, 181), (318, 172, 343, 181), (424, 172, 450, 181)),
            "total_revenue": ((36, 141, 88, 151), (318, 141, 343, 151), (424, 141, 450, 151)),
        },
        printed_bbox=(36, 751, 215, 765),
        management_page=18,
        management_footer=(36, 751, 208, 765),
        management_bbox=(36, 604, 566, 623),
        table_anchor="T1 Financial highlights",
    ),
}


def normalize(text: str) -> str:
    return " ".join(text.split())


def region(page, bbox: BBox) -> str:
    rect = pymupdf.Rect(bbox)
    text = " ".join(word[4] for word in page.get_text("words") if rect.contains(word[:4]))
    if not text:
        raise ParseError(f"Empty reviewed PDF zone on page {page.number + 1}")
    return text


def matches_quarter_column(
    heading: str, quarter_end: date, report_period: str, fact_period: str
) -> bool:
    if fact_period not in (report_period, previous_year(report_period)):
        return False
    year = quarter_end.year - int(fact_period != report_period)
    month = MONTHS[quarter_end.month - 1]
    day = quarter_end.day
    date_forms = rf"(?:{month} {day},? {year}|{year} {month[:3]}\. {day})"
    return re.fullmatch(rf"{date_forms}(?: \(\d+\))*", heading) is not None


def matches_printed_page(label: str, number: int) -> bool:
    return label.removeprefix("Page ").split()[0] == str(number)


def matches_row_label(source_id: str, metric: str, label: str) -> bool:
    profile = PROFILES[source_id]
    expected = profile.net_income_label if metric == "net_income" else LABELS[metric]
    return expected.casefold() == label.casefold()


def parse_official(source: Source, data: bytes) -> ParsedReport:
    digest = sha256(data).hexdigest()
    if digest != source.sha256 or source.id not in PROFILES:
        raise ParseError("Official PDF does not match a reviewed edition and content hash.")
    profile = PROFILES[source.id]
    doc_id = stable_id(source.id, digest, PARSER)
    evidence, facts = [], []
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        page = pdf[profile.table_page - 1]
        page_text = normalize(page.get_text())
        if profile.table_anchor not in page_text or "three months ended" not in page_text:
            raise ParseError("The reviewed consolidated quarterly table is missing.")
        printed_page = profile.table_printed_page or profile.table_page
        if not matches_printed_page(region(page, profile.printed_bbox), printed_page):
            raise ParseError("The reviewed financial highlights page number changed.")
        periods = (source.period, previous_year(source.period))
        columns = tuple(region(page, box) for box in profile.headings)
        for header, period in zip(columns, periods, strict=True):
            if not matches_quarter_column(header, source.quarter_end, source.period, period):
                raise ParseError(f"The reviewed column does not belong to {period}: {header}")
        for metric, (row_box, *cells) in profile.rows.items():
            label = region(page, row_box)
            if not matches_row_label(source.id, metric, label):
                raise ParseError(f"Unexpected published metric label: {label}")
            for idx, box in enumerate(cells):
                raw = region(page, box)
                evidence_id = stable_id(doc_id, "cell", metric, periods[idx])
                evidence.append(
                    Evidence(
                        id=evidence_id,
                        page=profile.table_page,
                        printed_page=printed_page,
                        bbox=box,
                        kind="table_cell",
                        text=f"Reported {label} | {columns[idx]} | CAD millions | {raw}",
                        metric=metric,
                        basis="reported",
                        row_label=label,
                        column_label=columns[idx],
                        currency="CAD",
                        unit="millions",
                        header_page=profile.table_page,
                        header_bbox=profile.headings[idx],
                        row_bbox=row_box,
                        raw_value=raw,
                        printed_bbox=profile.printed_bbox,
                        fact_period=periods[idx],
                    )
                )
                facts.append(
                    Fact(
                        id=stable_id(evidence_id, "fact"),
                        evidence_id=evidence_id,
                        metric=metric,
                        basis="reported",
                        scope="consolidated",
                        period=periods[idx],
                        window="quarter",
                        value=parse_amount(raw),
                        restated=False,
                    )
                )
        if profile.management_page is not None:
            if profile.management_footer is None or profile.management_bbox is None:
                raise ParseError("Missing reviewed management discussion zones.")
            management = pdf[profile.management_page - 1]
            if not matches_printed_page(
                region(management, profile.management_footer), profile.management_page
            ):
                raise ParseError("The reviewed management discussion page number changed.")
            evidence.append(
                Evidence(
                    id=stable_id(doc_id, "management", "net_income"),
                    kind="management",
                    page=profile.management_page,
                    printed_page=profile.management_page,
                    bbox=profile.management_bbox,
                    text=region(management, profile.management_bbox),
                    metric="net_income",
                    basis="reported",
                    printed_bbox=profile.management_footer,
                )
            )
        document = Document(doc_id, source, digest, PARSER, len(pdf), ())
    return ParsedReport(document, tuple(evidence), tuple(facts), data)

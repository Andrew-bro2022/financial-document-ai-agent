import json
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

PERIOD = re.compile(r"FY(\d{4}) Q([1-4])")
METRICS = {"net_income": "net income", "total_revenue": "total revenue"}
PARSER_VERSION = "fixture-layout-v1"
CORPORA = ("demo", "official")
ROOT = Path(__file__).resolve().parents[2]
BBox = tuple[float, float, float, float]


def previous_year(period: str) -> str:
    match = PERIOD.fullmatch(period)
    if match is None:
        raise ValueError(f"Invalid fiscal period: {period}")
    year, quarter = match.groups()
    return f"FY{int(year) - 1:04d} Q{quarter}"


def stable_id(*components: object) -> UUID:
    return uuid5(NAMESPACE_URL, json.dumps(["financial-document-ai-agent", *map(str, components)]))


@dataclass(frozen=True)
class Source:
    id: str
    institution: str
    period: str
    quarter_end: date
    report_date: date
    title: str
    file: str
    corpus: str = "demo"
    url: str | None = None
    sha256: str | None = None
    retrieved_at: str | None = None


@dataclass(frozen=True)
class Document:
    id: UUID
    source: Source
    sha256: str
    parser_version: str
    page_count: int
    scan_pages: tuple[int, ...]


@dataclass(frozen=True)
class Evidence:
    id: UUID
    page: int
    printed_page: int
    bbox: BBox
    text: str
    kind: str
    metric: str | None = None
    basis: str | None = None
    row_label: str | None = None
    column_label: str | None = None
    currency: str | None = None
    unit: str | None = None
    header_page: int | None = None
    header_bbox: BBox | None = None
    row_bbox: BBox | None = None
    raw_value: str | None = None
    printed_bbox: BBox | None = None
    fact_period: str | None = None


@dataclass(frozen=True)
class Fact:
    id: UUID
    evidence_id: UUID
    metric: str
    basis: str
    scope: str
    period: str
    window: str
    value: Decimal | None
    restated: bool


@dataclass(frozen=True)
class ParsedReport:
    document: Document
    evidence: tuple[Evidence, ...]
    facts: tuple[Fact, ...]
    pdf: bytes


def load_sources(corpus: str = "demo") -> list[Source]:
    if corpus not in CORPORA:
        raise ValueError(f"Unknown corpus: {corpus}")
    name = "sources.json" if corpus == "demo" else "official-sources.json"
    rows = json.loads((ROOT / "data" / name).read_text(encoding="utf-8"))
    return [
        Source(
            **(
                row
                | {
                    "quarter_end": date.fromisoformat(row["quarter_end"]),
                    "report_date": date.fromisoformat(row["report_date"]),
                    "corpus": corpus,
                }
            )
        )
        for row in rows
    ]

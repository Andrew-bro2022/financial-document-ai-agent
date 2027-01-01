"""Measure local OCR on image-only copies of the fictional bank reports."""

import argparse
import json
import sys
from dataclasses import dataclass
from hashlib import sha256
from os import environ
from pathlib import Path
from time import perf_counter

import pymupdf

from financial_agent.ingest import ParseError, parse_report, validate_report
from financial_agent.models import ROOT, BBox, ParsedReport, load_sources


@dataclass(frozen=True)
class Target:
    kind: str
    page: int
    box: BBox
    text: str


def targets(report: ParsedReport) -> list[Target]:
    evidence = {item.id: item for item in report.evidence}
    fields = {}
    for fact in report.facts:
        if fact.basis != "reported" or fact.window != "quarter":
            continue
        item = evidence[fact.evidence_id]
        for target in (
            Target("amount", item.page, item.bbox, item.raw_value),
            Target("row_label", item.page, item.row_bbox, item.row_label),
            Target("quarter_header", item.header_page, item.header_bbox, item.column_label),
        ):
            fields[target] = None
    return list(fields)


def measure(tessdata: Path, dpi: int) -> dict:
    strategies = ("full_page", "known_crop")
    scores = {
        strategy: {
            kind: {"exact": 0, "total": 0} for kind in ("amount", "row_label", "quarter_header")
        }
        for strategy in strategies
    }
    elapsed = dict.fromkeys(strategies, 0.0)
    failures = []
    rejected = []
    for source in load_sources():
        path = ROOT / "data/pdfs" / source.file
        reference = parse_report(source, path.read_bytes())
        validate_report(reference)
        fields = targets(reference)
        with pymupdf.open(path) as original, pymupdf.open() as scan:
            for page in original:
                start = perf_counter()
                pixels = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
                ocr = pixels.pdfocr_tobytes(language="eng", tessdata=str(tessdata))
                with pymupdf.open(stream=ocr, filetype="pdf") as recognized:
                    transform = page.rect.torect(recognized[0].rect)
                    for field in fields:
                        if field.page == page.number + 1:
                            observed = recognized[0].get_textbox(
                                pymupdf.Rect(field.box) * transform
                            )
                            record(scores, failures, "full_page", source.id, field, observed)
                elapsed["full_page"] += perf_counter() - start

                scan.new_page(width=page.rect.width, height=page.rect.height).insert_image(
                    page.rect, pixmap=pixels
                )
            parsed_scan = parse_report(source, scan.tobytes())
            if parsed_scan.document.scan_pages != tuple(range(1, len(scan) + 1)):
                raise RuntimeError(f"The rasterized report unexpectedly had text: {source.id}")
            try:
                validate_report(parsed_scan)
            except ParseError as exc:
                rejected.append({"source_id": source.id, "reason": str(exc)})
            else:
                raise RuntimeError(f"Ingestion accepted an image-only report: {source.id}")

            start = perf_counter()
            for field in fields:
                page = original[field.page - 1]
                x0, y0, x1, y1 = field.box
                clip = pymupdf.Rect(x0 + 2, y0 + 2, x1 - 2, y1 - 2)
                pixels = page.get_pixmap(dpi=dpi, clip=clip, colorspace=pymupdf.csRGB, alpha=False)
                ocr = pixels.pdfocr_tobytes(language="eng", tessdata=str(tessdata))
                with pymupdf.open(stream=ocr, filetype="pdf") as recognized:
                    record(
                        scores, failures, "known_crop", source.id, field, recognized[0].get_text()
                    )
            elapsed["known_crop"] += perf_counter() - start
    return {
        "dpi": dpi,
        "scores": scores,
        "elapsed_ms": {strategy: round(seconds * 1000) for strategy, seconds in elapsed.items()},
        "scan_rejections": rejected,
        "field_mismatches": failures,
    }


def record(scores, failures, strategy, source_id, target, observed) -> None:
    value = " ".join(observed.split())
    score = scores[strategy][target.kind]
    score["total"] += 1
    if value == target.text:
        score["exact"] += 1
    else:
        failures.append(
            {
                "strategy": strategy,
                "source_id": source_id,
                "page": target.page,
                "kind": target.kind,
                "expected": target.text,
                "observed": value,
            }
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tessdata", required=True, type=Path, help="Directory containing eng.traineddata"
    )
    args = parser.parse_args()
    tessdata = args.tessdata.resolve()
    language_data = tessdata / "eng.traineddata"
    if not language_data.is_file():
        parser.error(f"English Tesseract data not found: {language_data}")
    if any(not (ROOT / "data/pdfs" / source.file).is_file() for source in load_sources()):
        parser.error("Generate the fictional reports with fixtures/generate.py first.")

    pymupdf.set_messages(stream=sys.stderr)
    environ["PYMUPDF_SUGGEST_LAYOUT_ANALYZER"] = "0"
    print(
        json.dumps(
            {
                "pymupdf_version": pymupdf.VersionBind,
                "tessdata_sha256": sha256(language_data.read_bytes()).hexdigest(),
                "runs": [measure(tessdata, dpi) for dpi in (150, 300)],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

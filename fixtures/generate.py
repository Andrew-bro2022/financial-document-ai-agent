"""Generate deterministic, entirely fictional bank reports."""

from pathlib import Path

import pymupdf

from financial_agent.models import ROOT, Source, load_sources, previous_year

DATA = {
    "Maple Bank": {
        "income": ("1,200", "1,000", "2,310"),
        "adjusted": ("1,260", "1,050", "2,450"),
        "revenue": ("4,100", "3,900", "8,020"),
        "adjusted_revenue": ("4,180", "3,980", "8,160"),
        "management": (
            "Management attributed the increase in reported net income to higher net "
            "interest income and lower provisions for credit losses."
        ),
    },
    "Harbour Bank": {
        "income": ("900", "1,000", "1,870"),
        "adjusted": ("965", "1,050", "1,980"),
        "revenue": ("3,500", "3,600", "7,050"),
        "adjusted_revenue": ("3,570", "3,660", "7,180"),
        "management": (
            "Management attributed the decrease in reported net income to higher credit "
            "loss provisions and higher operating expenses."
        ),
    },
}


def write_table(page, rows, top=176):
    stops = (48, 246, 350, 454, 564)
    height = 28
    bottom = top + len(rows) * height
    for x in stops:
        page.draw_line((x, top), (x, bottom))
    for index in range(len(rows) + 1):
        y = top + index * height
        page.draw_line((stops[0], y), (stops[-1], y))
    for index, row in enumerate(rows):
        for col, value in enumerate(row):
            page.insert_text((stops[col] + 8, top + index * height + 18), value, fontsize=9)


def write_header(page, source, page_number):
    page.insert_text((48, 52), source.title, fontsize=20, fontname="hebo")
    page.insert_text((48, 76), "Fictional bank | Illustrative financial information", fontsize=10)
    page.insert_text((48, 100), f"Fiscal period: {source.period}", fontsize=11)
    page.insert_text((48, 116), f"Quarter ended: {source.quarter_end.isoformat()}", fontsize=11)
    page.insert_text((48, 132), f"Report date: {source.report_date.isoformat()}", fontsize=11)
    page.insert_text((48, 754), f"Printed page: {page_number + 3}", fontsize=10)


def generate(source: Source, destination: Path) -> None:
    bank = DATA[source.institution]
    header = (
        "CAD millions",
        f"{source.period} Quarter",
        f"{previous_year(source.period)} Quarter",
        f"{source.period} YTD",
    )
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=612, height=792)
        write_header(page, source, 1)
        page.insert_text((48, 158), "Consolidated results", fontsize=13, fontname="hebo")
        write_table(
            page,
            [
                header,
                ("Reported net income", *bank["income"]),
                ("Adjusted net income", *bank["adjusted"]),
            ],
        )
        page = pdf.new_page(width=612, height=792)
        write_header(page, source, 2)
        page.insert_text(
            (48, 158), "Consolidated results (continued)", fontsize=13, fontname="hebo"
        )
        rows = [
            ("Reported total revenue", *bank["revenue"]),
            ("Adjusted total revenue", *bank["adjusted_revenue"]),
        ]
        if source.institution == "Harbour Bank":
            rows.insert(0, header)
        write_table(page, rows)
        page.insert_text(
            (48, 312), "Management discussion: Reported net income", fontsize=13, fontname="hebo"
        )
        page.insert_textbox((48, 330, 560, 385), bank["management"], fontsize=11)
        pdf.set_metadata({"title": source.title, "producer": "Financial Document AI Agent"})
        destination.parent.mkdir(parents=True, exist_ok=True)
        pdf.save(destination, no_new_id=True, deflate=True)


if __name__ == "__main__":
    for report in load_sources():
        path = ROOT / "data/pdfs" / report.file
        generate(report, path)
        print(path.relative_to(ROOT))

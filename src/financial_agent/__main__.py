"""Local command-line entry point."""

import argparse
import json
import logging
import sys
from os import environ
from pathlib import Path
from uuid import UUID

import pymupdf
from psycopg import Error as DatabaseError

from .embeddings import MiniLM, ModelUnavailable
from .evaluation import run_evaluation
from .generation import ExtractiveModel
from .models import CORPORA, ROOT, load_sources
from .portfolio_eval import evaluate_portfolio
from .storage import connect, import_report, migrate
from .workflow import DEMO_MANAGEMENT, DEMO_QUESTION, answer_question, export_evidence, result


def print_json(payload) -> None:
    print(json.dumps(payload, default=str, indent=2))


def select_mode(requested, download):
    if requested == "keyword":
        return requested, None, None
    try:
        return requested, MiniLM(allow_download=download), None
    except ModelUnavailable as exc:
        return "keyword", None, str(exc)


def seed(conn, pdf_dir: Path, corpus: str = "demo"):
    reports = []
    for source in load_sources(corpus):
        created, activated = import_report(conn, source, (pdf_dir / source.file).read_bytes())
        reports.append({"source_id": source.id, "created": created, "activated": activated})
    return reports


def main(argv=None) -> int:
    pymupdf.set_messages(stream=sys.stderr)
    # PyMuPDF prints this optional package suggestion directly to stdout.
    environ["PYMUPDF_SUGGEST_LAYOUT_ANALYZER"] = "0"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verbose", action="store_true", help="Log model and citation metadata.")
    commands = parser.add_subparsers(dest="command", required=True)
    ingest = commands.add_parser("ingest", help="Migrate and import PDFs from a registered corpus.")
    ingest.add_argument("--pdf-dir", type=Path, default=ROOT / "data/pdfs")
    modes = ("keyword", "vector", "hybrid")
    demo = commands.add_parser("demo", help="Run comparison, management and missing-quarter demos.")
    ask = commands.add_parser("ask", help="Run a supported English or French question.")
    ask.add_argument("question")
    evaluate = commands.add_parser("evaluate", help="Score the labelled demo cases.")
    evaluate.add_argument("--suite", choices=["smoke", "portfolio", "expanded"], default="smoke")
    evaluate.add_argument("--corpus", choices=(*CORPORA, "all"), default="demo")
    evaluate.add_argument("--split", choices=["development", "holdout", "all"], default="all")
    evaluate.add_argument(
        "--management-only", action="store_true", help="Score only management explanation cases."
    )
    for command in (ask, evaluate):
        command.add_argument("--generation", choices=["template", "model"], default="template")
    for command in (ask, demo, evaluate):
        command.add_argument(
            "--mode", choices=(*modes, "all") if command == evaluate else modes, default="keyword"
        )
        command.add_argument(
            "--download-model",
            action="store_true",
            help="Allow downloading the pinned model if it is missing.",
        )
    evidence = commands.add_parser(
        "evidence", help="Verify a citation and export its original PDF."
    )
    evidence.add_argument("id", type=UUID)
    evidence.add_argument("--output", type=Path, required=True)
    for command in (ingest, ask, evidence):
        command.add_argument("--corpus", choices=CORPORA, default="demo")
    args = parser.parse_args(argv)
    if args.verbose:
        logging.basicConfig(level=logging.INFO)

    mode = "keyword"
    reason = None
    try:
        generator = None
        if getattr(args, "generation", "template") == "model":
            generator = ExtractiveModel.configured()
            if generator is None:
                raise ValueError(
                    "Configure FINANCIAL_AGENT_MODEL_URL and FINANCIAL_AGENT_MODEL_ID."
                )

        def score(conn, mode, model, reason):
            if args.suite in {"portfolio", "expanded"}:
                return evaluate_portfolio(
                    conn,
                    args.corpus,
                    args.split,
                    mode,
                    model,
                    reason,
                    generator,
                    expanded=args.suite == "expanded",
                    management_only=args.management_only,
                )
            if (
                args.corpus != "demo"
                or args.split != "all"
                or generator is not None
                or args.management_only
            ):
                raise ValueError(
                    "Use --suite portfolio for corpus, split, scope or generation selection."
                )
            return run_evaluation(conn, mode, model, reason)

        with connect() as conn:
            conn.autocommit = True
            if args.command == "ingest":
                migrate(conn, vectors=False)
                print_json(seed(conn, args.pdf_dir, args.corpus))
                return 0
            if args.command == "evidence":
                print_json(export_evidence(conn, args.id, args.output, args.corpus))
                return 0

            if args.mode == "all":
                mode, model, reason = select_mode("vector", args.download_model)
                if model is not None:
                    migrate(conn)
                metrics = [score(conn, "keyword", None, None)]
                if model is not None:
                    metrics += [score(conn, option, model, None) for option in ("vector", "hybrid")]
                print_json({"requested_mode": "all", "mode_reason": reason, "results": metrics})
                return 0

            mode, model, reason = select_mode(args.mode, args.download_model)
            if model is not None:
                migrate(conn)
            if args.command == "evaluate":
                print_json(score(conn, mode, model, reason))
                return 0
            questions = (
                [args.question]
                if args.command == "ask"
                else [
                    DEMO_QUESTION,
                    DEMO_MANAGEMENT,
                    DEMO_QUESTION.replace("FY2025 Q2", "FY2026 Q4"),
                ]
            )
            replies = [
                answer_question(
                    conn,
                    question,
                    mode,
                    model,
                    mode_reason=reason,
                    corpus=args.corpus if args.command == "ask" else "demo",
                    generator=generator,
                )
                for question in questions
            ]
            if args.command == "ask":
                print_json(replies[0])
            else:
                print_json(
                    [
                        {"question": question, **reply}
                        for question, reply in zip(questions, replies, strict=True)
                    ]
                )
            return int(any(reply["status"] == "error" for reply in replies))
    except DatabaseError as exc:
        detail = (
            str(exc).strip().splitlines()[0]
            if exc.sqlstate in {"0A000", "58P01"}
            else type(exc).__name__
        )
        payload = result(
            mode, "error", reason=f"Database operation failed ({detail}).", mode_reason=reason
        )
    except (ValueError, OSError, RuntimeError) as exc:
        payload = result(mode, "error", reason=str(exc), mode_reason=reason)
    print_json(payload)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

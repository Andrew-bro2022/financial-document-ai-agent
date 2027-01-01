"""Read-only report tools over the local Model Context Protocol stdio transport."""

import sys
from contextlib import contextmanager
from os import environ
from typing import Any
from uuid import UUID

import pymupdf
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import api

server = MCPServer(
    "Financial Document AI Agent",
    instructions=(
        "Choose the demo or official report corpus, then use list_reports to check coverage. "
        "Ask in English or French about reported quarterly net income or total revenue. "
        "Use get_evidence to resolve citation IDs in the same corpus."
    ),
)
READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)


@contextmanager
def tool_errors():
    try:
        yield
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from exc


@server.tool(annotations=READ_ONLY)
def list_reports(corpus: api.Corpus = "demo") -> dict[str, list[dict[str, Any]]]:
    """List active quarterly reports, their dates and their PDF links."""
    with tool_errors():
        return {"reports": jsonable_encoder(api.documents(corpus))}


@server.tool(annotations=READ_ONLY)
def ask_report(question: api.QuestionText, corpus: api.Corpus = "demo") -> dict[str, Any]:
    """Answer a supported quarterly question with calculations, citations or evidence gaps."""
    with tool_errors():
        return jsonable_encoder(api.ask(api.Question(question=question, corpus=corpus)))


@server.tool(annotations=READ_ONLY)
def get_evidence(evidence_id: UUID, corpus: api.Corpus = "demo") -> dict[str, Any]:
    """Verify an evidence ID against its active source PDF and return the cited page and cell."""
    with tool_errors():
        return jsonable_encoder(api.evidence(evidence_id, corpus))


def main() -> None:
    pymupdf.set_messages(stream=sys.stderr)
    # Keep PyMuPDF's optional package suggestion off the protocol stream.
    environ["PYMUPDF_SUGGEST_LAYOUT_ANALYZER"] = "0"
    server.run(transport="stdio")


if __name__ == "__main__":
    main()

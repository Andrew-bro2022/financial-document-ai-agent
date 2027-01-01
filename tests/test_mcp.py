import asyncio
import os
import sys

import pytest
from psycopg.conninfo import make_conninfo

from financial_agent.models import ROOT
from financial_agent.workflow import DEMO_QUESTION

mcp = pytest.importorskip("mcp")


def test_report_tools_over_stdio(seeded_db):
    schema = seeded_db.execute("SELECT current_schema() AS name").fetchone()["name"]
    dsn = make_conninfo(
        os.environ["FINANCIAL_AGENT_TEST_DATABASE_URL"],
        options=f"-c search_path={schema},public -c default_transaction_read_only=on",
    )
    server = mcp.StdioServerParameters(
        command=sys.executable,
        args=["-m", "financial_agent.mcp_server"],
        env={"FINANCIAL_AGENT_DATABASE_URL": dsn},
        cwd=ROOT,
    )

    async def exercise_tools():
        async with mcp.Client(server, read_timeout_seconds=20) as client:
            tools = await client.list_tools()
            assert {tool.name for tool in tools.tools} == {
                "list_reports",
                "ask_report",
                "get_evidence",
            }
            assert all(tool.annotations.read_only_hint for tool in tools.tools)

            reports = await client.call_tool("list_reports")
            assert not reports.is_error
            assert len(reports.structured_content["reports"]) == 2
            official = await client.call_tool("list_reports", {"corpus": "official"})
            assert not official.is_error
            assert official.structured_content["reports"] == []

            reply = await client.call_tool("ask_report", {"question": DEMO_QUESTION})
            assert not reply.is_error
            answer = reply.structured_content
            assert answer["status"] == "answered"
            assert {row["yoy_pct"] for row in answer["calculations"]} == {"20.00", "-10.00"}
            french = await client.call_tool(
                "ask_report",
                {
                    "question": "Comment le bénéfice net déclaré a-t-il évolué sur un an "
                    "pour Maple Bank et Harbour Bank au T2 2025 ?"
                },
            )
            assert not french.is_error
            assert french.structured_content == answer
            cited = answer["evidence"][0]
            evidence = await client.call_tool("get_evidence", {"evidence_id": cited["id"]})
            assert not evidence.is_error
            assert evidence.structured_content["pdf_url"] == cited["pdf_url"]
            assert cited["pdf_url"].endswith("#page=1")

            wrong_corpus = await client.call_tool(
                "get_evidence", {"evidence_id": cited["id"], "corpus": "official"}
            )
            assert wrong_corpus.is_error
            assert "unavailable in this active corpus" in wrong_corpus.content[0].text
            invalid = await client.call_tool("ask_report", {"question": "  "})
            assert invalid.is_error

            missing = await client.call_tool(
                "ask_report", {"question": DEMO_QUESTION.replace("FY2025 Q2", "FY2026 Q4")}
            )
            assert not missing.is_error
            assert missing.structured_content["status"] == "insufficient_evidence"
            assert len(missing.structured_content["missing"]) == 2

    asyncio.run(exercise_tools())

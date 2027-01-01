from dataclasses import replace
from pathlib import Path

import pytest

from financial_agent.embeddings import CACHE, MODEL_KEY, MiniLM, index_active_evidence
from financial_agent.retrieval import Retriever, Subquery, query_facts

MAPLE = Subquery("Maple Bank", "FY2025 Q2", "net_income", "table_cell", "net income")
HARBOUR = Subquery("Harbour Bank", "FY2025 Q2", "net_income", "table_cell", "net income")
PERIODS = ["FY2025 Q2", "FY2024 Q2"]


def assert_period_filter(retriever):
    for period in PERIODS:
        rows = retriever.search([replace(MAPLE, fact_period=period)], limit=10)
        assert len(rows) == 1
        assert rows[0]["report_period"] == MAPLE.period
        assert rows[0]["location"]["column_label"] == f"{period} Quarter"


def test_keyword_and_structured_filtering(seeded_db):
    rows = Retriever(seeded_db).search([MAPLE, HARBOUR, MAPLE], limit=5)
    assert len({row["id"] for row in rows}) == 5
    assert [row["institution"] for row in rows[:2]] == ["Maple Bank", "Harbour Bank"]
    assert all(row["report_period"] == MAPLE.period and row["basis"] == "reported" for row in rows)
    assert all(row["metric"] == "net_income" for row in rows)
    assert_period_filter(Retriever(seeded_db))
    maple = {fact["period"]: fact["amount"] for fact in query_facts(seeded_db, MAPLE, PERIODS)}
    assert maple == {"FY2025 Q2": 1200, "FY2024 Q2": 1000}
    assert not Retriever(seeded_db).search(
        [Subquery("Maple Bank", "FY2026 Q4", "net_income", "table_cell", "net income")]
    )


def test_vector_hybrid_and_cache(seeded_db):
    if not Path(CACHE).is_dir():
        pytest.skip("Cache the MiniLM model to exercise real vector inference")
    model = MiniLM()
    first = index_active_evidence(seeded_db, model)
    assert first["encoded"] > 0
    assert first["linked"] == 26
    assert index_active_evidence(seeded_db, model) == {
        "model_key": MODEL_KEY,
        "encoded": 0,
        "linked": 0,
    }
    query = Subquery(
        "Maple Bank",
        "FY2025 Q2",
        "net_income",
        "management",
        "What did executives attribute the change to?",
    )
    assert Retriever(seeded_db).search([query]) == []
    for mode in ("vector", "hybrid"):
        retriever = Retriever(seeded_db, mode, model)
        rows = retriever.search([query])
        assert len(rows) == 1
        assert rows[0]["page"] == 2
        assert rows[0]["body"].startswith("Management attributed")
        assert_period_filter(retriever)

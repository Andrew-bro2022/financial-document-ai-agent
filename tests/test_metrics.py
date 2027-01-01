from decimal import Decimal

import pytest

from financial_agent.metrics import compare, display


def facts(now, then):
    common = {
        "institution": "Maple Bank",
        "metric": "net_income",
        "currency": "CAD",
        "unit": "millions",
        "basis": "reported",
        "scope": "consolidated",
        "period_window": "quarter",
        "report_period": "FY2025 Q2",
        "document_id": "v1",
        "restated": False,
    }
    return (
        common | {"period": "FY2025 Q2", "amount": Decimal(now)},
        common | {"period": "FY2024 Q2", "amount": Decimal(then)},
    )


@pytest.mark.parametrize(
    ("now", "then", "delta", "pct"),
    [
        ("1200", "1000", "200.00", "20.00"),
        ("900", "1000", "-100.00", "-10.00"),
        ("3", "0", "3.00", None),
        ("2", "-5", "7.00", None),
    ],
)
def test_compatible_comparisons(now, then, delta, pct):
    result = compare(*facts(now, then))
    assert display(result.delta) == delta
    assert (display(result.yoy_pct) if result.yoy_pct is not None else None) == pct
    assert bool(result.note) == (pct is None)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("currency", "USD"),
        ("unit", "thousands"),
        ("basis", "adjusted"),
        ("scope", "segment"),
        ("period", "FY2024 Q1"),
        ("period_window", "ytd"),
        ("document_id", "v2"),
        ("restated", True),
        ("amount", None),
    ],
)
def test_refuses_incompatible_inputs(field, value):
    current, prior = facts("1200", "1000")
    with pytest.raises(ValueError):
        compare(current, prior | {field: value})


def test_round_half_up_and_no_negative_zero():
    assert display(Decimal("1.005")) == "1.01"
    assert display(Decimal("-1.005")) == "-1.01"
    assert display(Decimal("-0.001")) == "0.00"

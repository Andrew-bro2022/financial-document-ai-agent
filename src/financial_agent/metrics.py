"""Match semantically compatible facts and calculate year-over-year changes."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, localcontext

from .models import previous_year


@dataclass(frozen=True)
class Change:
    delta: Decimal
    yoy_pct: Decimal | None
    note: str | None


def compare(current: dict, prior: dict, *, across_quarters: bool = False) -> Change:
    fields = ("institution", "metric", "currency", "unit", "basis", "scope", "period_window")
    if any(current[field] != prior[field] for field in fields):
        raise ValueError(
            "Inputs disagree on institution, metric, currency, unit, or reporting basis"
        )
    if (
        current["period_window"] != "quarter"
        or current["scope"] != "consolidated"
        or current["basis"] != "reported"
    ):
        raise ValueError("The comparison requires reported consolidated quarterly figures")
    if across_quarters:
        if (
            current["period"] != current["report_period"]
            or prior["period"] != prior["report_period"]
            or prior["period"] >= current["period"]
            or prior["quarter_end"] >= current["quarter_end"]
            or current["document_id"] == prior["document_id"]
        ):
            raise ValueError("Cross-quarter inputs require two ordered original quarterly reports")
    elif current["period"] != current["report_period"] or (
        prior["period"] != previous_year(current["period"])
        or current["document_id"] != prior["document_id"]
    ):
        raise ValueError("Inputs must cover equivalent fiscal quarters in the same active report")
    if current["restated"] or prior["restated"]:
        raise ValueError("The report flags a restatement that requires reconciliation")
    now, then = current["amount"], prior["amount"]
    if now is None or then is None:
        raise ValueError("At least one report cell has no numeric value")

    with localcontext() as context:
        context.prec = max(34, sum(len(value.as_tuple().digits) for value in (now, then)) + 10)
        delta = now - then
        if then <= 0:
            note = (
                "Percentage change requires a positive baseline value."
                if across_quarters
                else "Year-over-year percent requires a positive prior value."
            )
            return Change(delta, None, note)
        return Change(delta, delta / then * Decimal(100), None)


def display(value: Decimal) -> str:
    rounded = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return str(rounded if rounded else rounded.copy_abs())

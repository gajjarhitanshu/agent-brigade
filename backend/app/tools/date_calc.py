"""Exact date arithmetic for notice periods, renewal dates and deadlines. The model must not do this in its head."""
import calendar
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from app.tools.registry import Tool, ToolContext, ToolError

# Only unambiguous formats. dd/mm vs mm/dd is refused on purpose: a wrong guess silently shifts a legal deadline.
FORMATS = ("%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y", "%B %d %Y")
MAX_AMOUNT = 100_000


def parse_date(text: str) -> date:
    s = " ".join(str(text).split())
    for f in FORMATS:
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            continue
    raise ToolError(f"cannot read date {text!r}: use YYYY-MM-DD (for example 2025-03-07). "
                    "Slash formats such as 03/07/2025 are refused because day/month order is ambiguous.")


def add_months(d: date, months: int) -> tuple[date, bool]:
    """Calendar months with month-end clamping (31 Jan + 1 month = 28/29 Feb). Returns (date, was_clamped)."""
    idx = d.year * 12 + (d.month - 1) + months
    y, m = divmod(idx, 12)
    m += 1
    if not 1 <= y <= 9999:
        raise ToolError("result is outside the supported year range")
    last = calendar.monthrange(y, m)[1]
    return date(y, m, min(d.day, last)), d.day > last


def add_business_days(d: date, n: int) -> date:
    """Skips Saturdays and Sundays only. Public holidays are NOT known."""
    step = 1 if n >= 0 else -1
    left = abs(n)
    while left:
        d += timedelta(days=step)
        if d.weekday() < 5:
            left -= 1
    return d


class DateArgs(BaseModel):
    operation: Literal["add", "diff", "weekday"] = Field(description="add: date plus/minus an amount; diff: days between two dates; weekday: day of week")
    date: str = Field(description="Start date, YYYY-MM-DD")
    other_date: str | None = Field(None, description="Second date for diff, YYYY-MM-DD")
    amount: int = Field(0, ge=-MAX_AMOUNT, le=MAX_AMOUNT, description="For add: how many units (negative = before)")
    unit: Literal["days", "weeks", "months", "years", "business_days"] = "days"


def _fmt(d: date) -> dict:
    return {"date": d.isoformat(), "weekday": calendar.day_name[d.weekday()]}


async def _run(a: DateArgs, ctx: ToolContext) -> dict:
    start = parse_date(a.date)
    if a.operation == "weekday":
        return _fmt(start)
    if a.operation == "diff":
        if not a.other_date:
            raise ToolError("diff needs other_date")
        end = parse_date(a.other_date)
        days = (end - start).days
        return {"from": start.isoformat(), "to": end.isoformat(), "days": days, "weeks": days // 7, "remaining_days": days % 7 if days >= 0 else -((-days) % 7),
                "note": "negative days mean other_date is before date"}
    try:
        if a.unit == "days":
            out, note = start + timedelta(days=a.amount), ""
        elif a.unit == "weeks":
            out, note = start + timedelta(weeks=a.amount), ""
        elif a.unit == "business_days":
            out, note = add_business_days(start, a.amount), "business days skip Saturdays and Sundays only; public holidays are not considered"
        else:
            out, clamped = add_months(start, a.amount * (12 if a.unit == "years" else 1))
            note = "the day was clamped to the last day of a shorter month" if clamped else ""
    except OverflowError as e:
        raise ToolError("result is outside the supported year range") from e
    return {"start": start.isoformat(), "expression": f"{start.isoformat()} {a.amount:+d} {a.unit}", **_fmt(out), **({"note": note} if note else {})}


date_calc = Tool("date_calc", "Exact date arithmetic: add or subtract days, weeks, months, years or business days; days between two dates; "
                 "weekday of a date. Always use it for notice periods, renewal and expiry dates; never calculate dates yourself.", DateArgs, _run)

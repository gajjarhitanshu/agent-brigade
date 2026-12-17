import pytest

from app.tools import default_registry
from app.tools.date_calc import add_business_days, add_months, parse_date
from app.tools.registry import ALL_TOOL_NAMES, ToolContext, ToolError

CTX = ToolContext()


async def call(**args):
    return await default_registry().call("date_calc", args, CTX)


# ---------- add ----------
@pytest.mark.parametrize("start,amount,unit,expected", [
    ("2025-01-31", 30, "days", "2025-03-02"),
    ("2025-03-01", -1, "days", "2025-02-28"),
    ("2024-03-01", -1, "days", "2024-02-29"),                 # leap year
    ("2025-06-15", 60, "days", "2025-08-14"),                 # a typical 60-day notice period
    ("2025-01-10", 2, "weeks", "2025-01-24"),
    ("2025-01-31", 1, "months", "2025-02-28"),                # month-end clamp
    ("2024-01-31", 1, "months", "2024-02-29"),
    ("2025-03-31", -1, "months", "2025-02-28"),
    ("2025-11-30", 3, "months", "2026-02-28"),                # crosses a year
    ("2024-02-29", 1, "years", "2025-02-28"),                 # leap day + 1 year
    ("2025-05-15", 2, "years", "2027-05-15"),
])
async def test_add(start, amount, unit, expected):
    out = (await call(operation="add", date=start, amount=amount, unit=unit))["result"]
    assert out["date"] == expected


async def test_add_reports_clamping_and_weekday():
    out = (await call(operation="add", date="2025-01-31", amount=1, unit="months"))["result"]
    assert out["weekday"] == "Friday" and "clamped" in out["note"]
    assert "clamped" not in (await call(operation="add", date="2025-01-15", amount=1, unit="months"))["result"].get("note", "")


@pytest.mark.parametrize("start,n,expected", [
    ("2025-03-07", 1, "2025-03-10"),      # Friday + 1 business day = Monday
    ("2025-03-07", 5, "2025-03-14"),
    ("2025-03-10", -1, "2025-03-07"),     # Monday - 1 = Friday
    ("2025-03-08", 1, "2025-03-10"),      # Saturday + 1 = Monday
    ("2025-03-07", 0, "2025-03-07"),
    ("2025-03-03", 20, "2025-03-31"),
])
def test_business_days(start, n, expected):
    assert add_business_days(parse_date(start), n).isoformat() == expected


async def test_business_days_warns_about_holidays():
    out = (await call(operation="add", date="2025-03-07", amount=1, unit="business_days"))["result"]
    assert out["date"] == "2025-03-10" and "holidays are not considered" in out["note"]


# ---------- diff / weekday ----------
async def test_diff_is_signed_and_exact():
    out = (await call(operation="diff", date="2025-01-01", other_date="2025-12-31"))["result"]
    assert out["days"] == 364 and out["weeks"] == 52 and out["remaining_days"] == 0
    assert (await call(operation="diff", date="2025-12-31", other_date="2025-01-01"))["result"]["days"] == -364
    assert (await call(operation="diff", date="2024-02-28", other_date="2024-03-01"))["result"]["days"] == 2   # leap day counted


async def test_diff_needs_the_second_date():
    assert "needs other_date" in (await call(operation="diff", date="2025-01-01"))["error"]


async def test_weekday():
    assert (await call(operation="weekday", date="2025-03-07"))["result"] == {"date": "2025-03-07", "weekday": "Friday"}


# ---------- parsing and refusals ----------
@pytest.mark.parametrize("text", ["2025-03-07", "7 March 2025", "7 Mar 2025", "March 7, 2025", "Mar 7, 2025", "  7   March   2025 "])
def test_unambiguous_formats_parse(text):
    assert parse_date(text).isoformat() == "2025-03-07"


@pytest.mark.parametrize("text", ["03/07/2025", "07/03/2025", "7-3-2025", "2025-02-30", "yesterday", "", "2025-13-01"])
def test_ambiguous_or_invalid_dates_are_refused(text):
    with pytest.raises(ToolError):
        parse_date(text)


async def test_slash_dates_are_refused_with_a_reason_the_model_can_act_on():
    err = (await call(operation="weekday", date="03/07/2025"))["error"]
    assert "YYYY-MM-DD" in err and "ambiguous" in err


async def test_limits_and_bad_arguments():
    assert "error" in await call(operation="add", date="2025-01-01", amount=10**7, unit="days")        # schema bound
    assert "error" in await call(operation="add", date="9999-12-31", amount=1, unit="days")             # overflow
    assert "error" in await call(operation="add", date="9999-12-31", amount=1, unit="months")
    assert "error" in await call(operation="add", date="0001-01-01", amount=-1, unit="years")
    assert "invalid arguments" in (await call(operation="multiply", date="2025-01-01"))["error"]


def test_month_arithmetic_roundtrip_properties():
    from datetime import date
    for d in (date(2025, 1, 31), date(2024, 2, 29), date(2025, 12, 1)):
        fwd, _ = add_months(d, 14)
        assert fwd.year * 12 + fwd.month == d.year * 12 + d.month + 14       # always lands exactly N months later


def test_registered_and_known_to_packs():
    assert "date_calc" in default_registry().names() and default_registry().names() == ALL_TOOL_NAMES
    spec = default_registry().specs(["date_calc"])[0]["function"]
    assert "never calculate dates yourself" in spec["description"] and "operation" in spec["parameters"]["properties"]

import pytest

from app.engine.grounding import check_tool_args, extract_dates

TEXT = ["2.1 This Agreement begins on 1 March 2025 and continues for an initial term of 24 months, ending on 28 February 2027.",
        "3.1 The Customer shall pay a monthly fee of EUR 4,800. Signed March 7, 2025 and sealed 2025-03-08."]


@pytest.mark.parametrize("text,expected", [
    ("ending on 28 February 2027", {"2027-02-28"}),
    ("on 1st March 2025", {"2025-03-01"}),
    ("dated March 7, 2025", {"2025-03-07"}),
    ("on 7 Sept 2025 and 3 Jan 2026", {"2025-09-07", "2026-01-03"}),
    ("2025-03-08", {"2025-03-08"}),
    ("31 February 2025 is not a date, 2025-13-40 neither", set()),
    ("no dates here, only 24 months and 90 days", set()),
])
def test_extract_dates(text, expected):
    assert extract_dates(text) == expected


def dc(date, other=None):
    return check_tool_args("date_calc", {"operation": "add", "date": date, **({"other_date": other} if other else {})}, TEXT, set(), set())


def test_a_date_written_in_the_documents_is_allowed_in_any_format():
    assert dc("2027-02-28") is None and dc("28 February 2027") is None and dc("March 1, 2025") is None


def test_an_invented_date_is_refused_with_a_message_that_sends_the_model_back_to_search():
    msg = dc("2025-06-15")
    assert msg and "2025-06-15" in msg and "Do not assume dates" in msg and "NOT FOUND IN THE DOCUMENTS" in msg


def test_both_dates_of_a_diff_must_be_grounded():
    assert dc("2025-03-01", other="2027-02-28") is None
    assert dc("2025-03-01", other="2026-01-01") is not None


def test_a_date_computed_earlier_by_the_tool_is_grounded_for_the_next_step():
    assert check_tool_args("date_calc", {"operation": "weekday", "date": "2026-11-30"}, TEXT, {"2026-11-30"}, set()) is None


def test_malformed_dates_are_left_for_the_tool_to_explain():
    assert dc("03/07/2025") is None


@pytest.mark.parametrize("expr,ok", [
    ("4800 * 24", True),            # 4,800 is in the text, 24 is a small unit count
    ("4,800 * 24", True),
    ("4800 * 12 * 2", True),
    ("5200 * 24", False),           # 5200 appears nowhere
    ("4800 * 24 + 1250.50", False),
    ("(4800 * 24) / 100", True),         # powers of ten are constants (percentages)
    ("4800 * 1000", True),
    ("4800 * 101", False),
    ("2 + 2", True),
])
def test_calculator_figures_must_come_from_the_documents_or_earlier_results(expr, ok):
    assert (check_tool_args("calculator", {"expression": expr}, TEXT, set(), set()) is None) is ok


def test_an_earlier_calculator_result_can_feed_the_next_calculation():
    assert check_tool_args("calculator", {"expression": "115200 / 12"}, TEXT, set(), {"115200"}) is None
    assert check_tool_args("calculator", {"expression": "115200 / 12"}, TEXT, set(), set()) is not None


def test_other_tools_are_never_checked():
    assert check_tool_args("kb_search", {"query": "anything 99999 2031-01-01"}, TEXT, set(), set()) is None

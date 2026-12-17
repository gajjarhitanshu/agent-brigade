"""Grounding of tool inputs: a date or a large number fed to a calculation must come from the documents.

Found by a real run: asked for a non-renewal deadline, the model never found the clause fixing the term end,
wrote "assumed to be 2025-06-15" and calculated from that invented date, and the wrong answer passed review.
Code cannot judge interpretation, but it can refuse invented inputs and send the model back to search.
"""
import re
from datetime import date

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"], 1)}
MONTHS |= {k[:3]: v for k, v in list(MONTHS.items())} | {"sept": 9}
_M = "|".join(sorted(MONTHS, key=len, reverse=True))
ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
DMY = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_M})\.?,?\s+(\d{{4}})\b", re.IGNORECASE)
MDY = re.compile(rf"\b({_M})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.IGNORECASE)
NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")
MIN_GROUNDED_DIGITS = 3      # numbers below 100 are unit counts (24 months, 12 months, 5%); larger ones must be in the text
POWER_OF_TEN = re.compile(r"10+")   # 100 and 1000 are conversion constants (percentages), not facts about the contract


def _safe(y: int, m: int, d: int) -> str | None:
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return None


def extract_dates(text: str) -> set[str]:
    """Every date written in the text, as ISO, from ISO, '28 February 2027' and 'February 28, 2027' forms."""
    out = {_safe(int(y), int(m), int(d)) for y, m, d in ISO.findall(text)}
    out |= {_safe(int(y), MONTHS[mo.lower()], int(d)) for d, mo, y in DMY.findall(text)}
    out |= {_safe(int(y), MONTHS[mo.lower()], int(d)) for mo, d, y in MDY.findall(text)}
    out.discard(None)
    return out


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in NUMBER.findall(text)}


def check_tool_args(tool: str, args: dict, source_texts: list[str], tool_dates: set[str], tool_numbers: set[str]) -> str | None:
    """None if the inputs are grounded; otherwise the message to hand back to the model."""
    haystack = "\n".join(source_texts)
    if tool == "date_calc":
        known = extract_dates(haystack) | tool_dates
        from app.tools.date_calc import parse_date
        from app.tools.registry import ToolError
        for key in ("date", "other_date"):
            raw = args.get(key)
            if not raw:
                continue
            try:
                iso = parse_date(raw).isoformat()
            except ToolError:
                continue
            if iso not in known:
                return (f"The date {raw} does not appear in the retrieved clauses, so it looks assumed or invented. Do not assume dates. "
                        "Search the knowledge base for the clause that states it (for example the start date, term length or end date "
                        "of the agreement) and use the date exactly as the document gives it. If the documents do not state it, "
                        "say NOT FOUND IN THE DOCUMENTS for that date instead of calculating.")
    elif tool == "calculator":
        known = _numbers(haystack) | tool_numbers
        loose = sorted(n for n in _numbers(str(args.get("expression", "")))
                       if len(n.replace(".", "")) >= MIN_GROUNDED_DIGITS and n not in known and not POWER_OF_TEN.fullmatch(n))
        if loose:
            return (f"The number(s) {', '.join(loose)} do not appear in the retrieved clauses or earlier results. Do not invent amounts. "
                    "Search for the clause that states them and use the figures exactly as written, or say NOT FOUND IN THE DOCUMENTS.")
    return None

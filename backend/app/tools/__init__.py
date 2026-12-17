from app.tools.calculator import calculator
from app.tools.date_calc import date_calc
from app.tools.kb_search import kb_search
from app.tools.pdf_parse import pdf_parse
from app.tools.registry import ToolRegistry


def default_registry() -> ToolRegistry:
    r = ToolRegistry()
    for t in (pdf_parse, calculator, kb_search, date_calc):
        r.register(t)
    return r

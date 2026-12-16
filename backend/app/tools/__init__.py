from app.tools.calculator import calculator
from app.tools.pdf_parse import pdf_parse
from app.tools.registry import ToolRegistry


def default_registry() -> ToolRegistry:
    r = ToolRegistry()
    r.register(pdf_parse)
    r.register(calculator)
    return r

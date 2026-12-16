import pymupdf
import pytest

from app.tools import default_registry
from app.tools.calculator import evaluate
from app.tools.registry import ALL_TOOL_NAMES, ToolContext, ToolError


@pytest.fixture
def ctx(tmp_path):
    doc = pymupdf.open()
    for text in ("Revenue was 40 million.", "Costs were 25 million."):
        doc.new_page().insert_text((72, 72), text)
    doc.save(tmp_path / "report.pdf")
    return ToolContext(upload_dir=tmp_path)


@pytest.mark.parametrize("expr,expected", [
    ("2 + 3", 5), ("(12.5 * 4) / 3", 50 / 3), ("2 ** 10", 1024), ("-5 + 10 % 3", -4),
    ("sqrt(16) + max(1, 2)", 6), ("round(10 / 4)", 2), ("pi * 2", 6.283185307179586),
])
def test_calculator_ok(expr, expected):
    assert evaluate(expr) == pytest.approx(expected)


@pytest.mark.parametrize("expr", [
    "__import__('os').system('ls')", "open('x')", "().__class__", "a + 1", "2 ** 99999",
    "1 / 0", "2 +", "True + 1", "lambda: 1", "x" * 600,
])
def test_calculator_rejects(expr):
    with pytest.raises(ToolError):
        evaluate(expr)


async def test_registry_calculator(ctx):
    r = default_registry()
    assert await r.call("calculator", {"expression": "2 + 3"}, ctx) == {"result": 5}
    assert "error" in await r.call("calculator", {"expression": "1/0"}, ctx)
    assert "invalid arguments" in (await r.call("calculator", {}, ctx))["error"]


async def test_pdf_parse(ctx):
    out = (await default_registry().call("pdf_parse", {"file": "report.pdf"}, ctx))["result"]
    assert out["total_pages"] == 2 and not out["truncated"]
    assert "[page 1]" in out["text"] and "Costs were 25 million" in out["text"]


async def test_pdf_parse_page_range(ctx):
    out = (await default_registry().call("pdf_parse", {"file": "report.pdf", "first_page": 2}, ctx))["result"]
    assert "Costs" in out["text"] and "Revenue" not in out["text"]


@pytest.mark.parametrize("name", ["../secret.pdf", "/etc/passwd", "missing.pdf"])
async def test_pdf_parse_blocks_bad_paths(ctx, name):
    assert "error" in await default_registry().call("pdf_parse", {"file": name}, ctx)


async def test_pdf_parse_corrupt_file(ctx):
    (ctx.upload_dir / "bad.pdf").write_bytes(b"not a pdf")
    assert "cannot read PDF" in (await default_registry().call("pdf_parse", {"file": "bad.pdf"}, ctx))["error"]


async def test_role_allowlist_enforced(ctx):
    r = default_registry()
    out = await r.call("calculator", {"expression": "1"}, ctx, allowed=["pdf_parse"])
    assert "not allowed" in out["error"]
    assert "unknown tool" in (await r.call("nope", {}, ctx))["error"]


def test_specs_only_for_allowed_tools():
    specs = default_registry().specs(["calculator"])
    assert [s["function"]["name"] for s in specs] == ["calculator"]
    assert "expression" in specs[0]["function"]["parameters"]["properties"]


def test_registered_tools_are_known_to_packs():
    assert default_registry().names() <= ALL_TOOL_NAMES

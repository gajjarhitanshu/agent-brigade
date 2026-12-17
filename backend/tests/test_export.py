import re
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace as NS

import httpx
import pymupdf
import pytest
from fastapi import FastAPI

from app.api import runs
from app.db.models import Run
from app.engine.runs import set_status
from app.events.schema import EventType as T
from app.export import build_markdown, build_pdf, filename, number_citations

C1, C2 = "aaaaaaaa-1111-2222-3333-444444444444", "bbbbbbbb-1111-2222-3333-444444444444"
DISCLAIMER = "This is an automated summary, not legal advice."
PACK = NS(id="contract_qa", name="Contract and policy Q&A", disclaimer=DISCLAIMER)
RAW = f"""## Short answer
Either party may terminate on 60 days’ written notice after the first 12 months [chunk:{C1}].

## Key clauses
- **§6.1 Termination, northwind_msa.pdf, page 2**
  > “Either party may terminate this Agreement for convenience by giving 60 days’ written notice” [chunk:{C1}]

## Risks and gaps
- Governing law is German law [chunk:{C2}].

## Not found in the documents
Nothing missing.
"""
SOURCES = [{"chunk_id": C1, "document": "northwind_msa.pdf", "heading": "§6.1 Termination", "page": 2},
           {"chunk_id": C2, "document": "northwind_msa.pdf", "heading": "§7.1 Governing Law", "page": 2}]
BILL = {"duration_ms": 91_000, "tokens": 14_190, "cost_usd": 0.0, "agents": [
    {"agent_id": "manager", "role": "manager", "tokens": 2_400, "duration_ms": 0},
    {"agent_id": "waiter-1", "role": "clause_finder", "tokens": 5_100, "duration_ms": 31_000}]}


def make_run(raw=RAW, flagged=False, unverified=0, sources=SOURCES):
    result = {"answer": raw, "raw_answer": raw, "sources": sources, "bill": BILL, "flagged": flagged,
              "unverified_quotes": unverified, "disclaimer": DISCLAIMER}
    return NS(id=uuid.UUID("12345678-aaaa-bbbb-cccc-1234567890ab"), question="How much notice is needed to terminate?",
              created_at=datetime(2026, 12, 17, 9, 30, tzinfo=UTC), result=result, status="served")


def ev(type, **payload):
    return NS(type=type, payload=payload)


EVENTS = [ev("plan.created", model="ollama_chat/qwen3:8b"), ev("review.rejected", reason="The answer cites chunk ids that were never retrieved: 2.")]


# ---------- Markdown ----------
def test_citations_become_numbers_matching_the_sources_table():
    out = number_citations(RAW, SOURCES)
    assert "[1]" in out and "[2]" in out and "chunk:" not in out
    assert "[chunk:ffffffff]" in number_citations("x [chunk:ffffffff]", SOURCES)         # unknown ids are left visible


def test_markdown_has_everything_the_reader_needs():
    md = build_markdown(make_run(), PACK, EVENTS)
    assert md.startswith("# Contract and policy Q&A: answer")
    for needle in ["How much notice is needed to terminate?", "2026-12-17 09:30 UTC", "12345678-aaaa-bbbb-cccc-1234567890ab",
                   "Passed the manager's review after 1 correction", "ollama_chat/qwen3:8b", "nothing was sent to a third party",
                   "## Short answer", "## Key clauses", "| 1 | northwind_msa.pdf | §6.1 Termination | 2 |", f"`{C1}`",
                   "## Review", "never retrieved", "## The bill", "| waiter-1 | clause_finder | 5,100 | 31.0 |", "**14,190**"]:
        assert needle in md, needle
    assert md.count(DISCLAIMER) == 2                       # at the top and again at the very end
    assert md.rstrip().endswith(f"*{DISCLAIMER}*")


def test_flagged_answers_say_so_loudly():
    md = build_markdown(make_run(flagged=True, unverified=2), PACK, [])
    assert "**FLAGGED" in md and "2 quotation(s) could not be confirmed" in md and "Passed the manager" not in md


def test_a_pack_without_a_disclaimer_exports_without_one():
    run = make_run(); run.result["disclaimer"] = ""
    assert "not legal advice" not in build_markdown(run, NS(id="demo", name="Demo", disclaimer=""), [])


def test_remote_models_are_not_described_as_local():
    md = build_markdown(make_run(), PACK, [ev("plan.created", model="gemini/gemini-3.5-flash")])
    assert "gemini/gemini-3.5-flash" in md and "nothing was sent to a third party" not in md


def test_markdown_table_cells_survive_pipes_and_missing_values():
    src = [{"chunk_id": C1, "document": "a|b.pdf", "heading": None, "page": None}]
    md = build_markdown(make_run(sources=src), PACK, [])
    assert "| 1 | a\\|b.pdf | - | - |" in md


def test_filename_is_safe_and_informative():
    assert filename(make_run(), PACK, "pdf") == "contract_qa-20261217-12345678.pdf".replace("_", "-")
    assert re.fullmatch(r"[a-z0-9\-]+\.md", filename(make_run(), NS(id="We!rd Pack/../x"), "md"))


# ---------- PDF ----------
def pdf_text(data: bytes) -> str:
    return "\n".join(p.get_text() for p in pymupdf.open(stream=data, filetype="pdf"))


def test_pdf_is_a_real_readable_document_with_the_content_and_page_numbers():
    pdf = build_pdf(build_markdown(make_run(), PACK, EVENTS), footer=DISCLAIMER)
    assert pdf[:5] == b"%PDF-"
    text = pdf_text(pdf)
    for needle in ["Contract and policy Q&A: answer", "How much notice is needed", "§6.1 Termination", "60 days’ written notice",
                   "Short answer", "northwind_msa.pdf", "waiter-1", "page 1 of 1", DISCLAIMER]:
        assert needle in text, needle


def test_long_answers_flow_onto_more_pages_with_numbered_footers():
    long_raw = RAW + "\n\n" + "\n\n".join(f"- Clause {i}: " + "The parties agree to the stated terms and conditions. " * 12 + f"[chunk:{C1}]" for i in range(60))
    pdf = build_pdf(build_markdown(make_run(long_raw), PACK, []), footer="x")
    doc = pymupdf.open(stream=pdf, filetype="pdf")
    assert len(doc) >= 3
    assert f"page {len(doc)} of {len(doc)}" in doc[-1].get_text() and "page 1 of" in doc[0].get_text()


def test_hostile_model_output_cannot_inject_html_into_the_pdf():
    evil = RAW + '\n\n<img src="file:///etc/passwd"><script>alert(1)</script> <b>bold?</b> <a href="http://evil.example">click</a>\n'
    pdf = build_pdf(build_markdown(make_run(evil), PACK, []))
    text = pdf_text(pdf)
    assert "<script>" in text and "<img" in text            # shown as literal text, not interpreted
    assert pymupdf.open(stream=pdf, filetype="pdf").page_count >= 1
    assert not any(link.get("uri") for p in pymupdf.open(stream=pdf, filetype="pdf") for link in p.get_links())


def test_unverified_quote_markers_survive_into_the_pdf():
    raw = RAW + '\n\n- [UNVERIFIED QUOTE, NOT FOUND IN THE CITED CLAUSE: "Either party must pay a penalty"]\n'
    assert "UNVERIFIED QUOTE" in pdf_text(build_pdf(build_markdown(make_run(raw, flagged=True, unverified=1), PACK, [])))


# ---------- HTTP ----------
@pytest.fixture
async def client(bus):
    app = FastAPI()
    app.include_router(runs.router)
    app.state.deps = NS(sessions=bus.sessions, packs={"contract_qa": PACK}, bus=bus, kb=None)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def served_run(bus):
    rid = uuid.uuid4()
    async with bus.sessions() as s, s.begin():
        s.add(Run(id=rid, pack_id="contract_qa", question="How much notice is needed to terminate?"))
    await bus.emit(rid, T.PLAN_CREATED, payload={"model": "ollama_chat/qwen3:8b"})
    await set_status(bus.sessions, rid, "served", make_run().result)
    return rid


async def test_downloads_are_attachments_with_the_right_types(client, bus):
    rid = await served_run(bus)
    async with client as c:
        md = await c.get(f"/runs/{rid}/export.md")
        pdf = await c.get(f"/runs/{rid}/export.pdf")
    assert md.status_code == pdf.status_code == 200
    assert md.headers["content-type"].startswith("text/markdown") and pdf.headers["content-type"] == "application/pdf"
    assert 'attachment; filename="contract-qa-' in md.headers["content-disposition"] and md.headers["content-disposition"].endswith('.md"')
    assert pdf.headers["content-disposition"].endswith('.pdf"') and md.headers["cache-control"] == "no-store"
    assert "Either party may terminate" in md.text and "ollama_chat/qwen3:8b" in md.text
    assert pdf.content[:5] == b"%PDF-" and "How much notice" in pdf_text(pdf.content)


async def test_only_served_runs_can_be_exported(client, bus):
    rid = uuid.uuid4()
    async with bus.sessions() as s, s.begin():
        s.add(Run(id=rid, pack_id="contract_qa", question="q?", status="running"))
    async with client as c:
        r = await c.get(f"/runs/{rid}/export.pdf")
        assert r.status_code == 409 and "running" in r.json()["detail"]
        assert (await c.get(f"/runs/{uuid.uuid4()}/export.md")).status_code == 404
        assert (await c.get(f"/runs/{rid}/export.docx")).status_code == 404

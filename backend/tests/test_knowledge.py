import httpx
import pymupdf
import pytest
from fastapi import FastAPI

from app.api import documents
from app.knowledge.chunk import MAX, chunk_segments, chunk_text
from app.knowledge.parse import IngestError, parse_document
from app.knowledge.service import or_query, rrf
from app.tools import default_registry
from app.tools.registry import ALL_TOOL_NAMES, ToolContext

MD = b"""# Finance
Revenue grew to 40 million dollars in 2025.

# Operations
The warehouse in Pune handles logistics for all regions.
"""


def make_pdf(*pages: str) -> bytes:
    doc = pymupdf.open()
    for t in pages:
        doc.new_page().insert_text((72, 72), t)
    return doc.tobytes()


# --- parse & chunk ---
def test_markdown_split_by_heading():
    segs = parse_document("a.md", MD)
    assert [(s["heading"], s["page"]) for s in segs] == [("Finance", None), ("Operations", None)]


def test_pdf_pages_kept():
    segs = parse_document("a.pdf", make_pdf("Page one text", "Page two text"))
    assert [s["page"] for s in segs] == [1, 2]


@pytest.mark.parametrize("name,data", [("a.exe", b"x"), ("a.txt", b"   \n "), ("a.pdf", make_pdf(""))])
def test_unsupported_or_empty(name, data):
    with pytest.raises(IngestError):
        parse_document(name, data)


def test_chunk_sizes_and_overlap():
    text = "\n\n".join(f"Paragraph {i}. " + "word " * 120 for i in range(40))
    chunks = chunk_text(text)
    assert len(chunks) > 3 and all(len(c) <= MAX for c in chunks)
    first_tail = chunks[0].split("\n\n")[-1][-100:]
    assert first_tail in chunks[1]  # overlap carried forward


def test_giant_paragraph_is_split():
    assert all(len(c) <= MAX for c in chunk_text("x" * 20000))


def test_chunks_keep_metadata_and_index():
    out = chunk_segments(parse_document("a.md", MD))
    assert [c["idx"] for c in out] == [0, 1] and out[1]["heading"] == "Operations"


# --- rank fusion helpers ---
def test_rrf_prefers_items_in_both_lists():
    s = rrf([["a", "b", "c"], ["b", "c", "d"]])
    assert max(s, key=s.get) == "b"
    assert s["a"] == pytest.approx(1 / 61)


def test_or_query():
    assert or_query("What is the revenue, revenue?!") == "what | is | the | revenue"
    assert or_query("???") == ""


# --- ingest + search ---
async def test_ingest_and_cache_by_hash(kb):
    doc, cached = await kb.ingest("notes.md", MD)
    assert not cached
    n_calls = len(kb.embed_calls)
    doc2, cached2 = await kb.ingest("renamed.md", MD)  # same bytes, different name
    assert cached2 and doc2.id == doc.id and len(kb.embed_calls) == n_calls
    assert (kb.upload_dir / f"{doc.file_hash}.md").exists()


async def test_hybrid_search_finds_relevant_chunk_with_citation_fields(kb):
    await kb.ingest("notes.md", MD)
    await kb.ingest("report.pdf", make_pdf("The cafeteria serves lunch daily.", "Revenue forecasts are uncertain."))
    hits = await kb.search("how many million dollars did revenue grow to in 2025")
    assert hits[0].document == "notes.md" and "40 million" in hits[0].text
    assert hits[0].chunk_id and hits[0].heading == "Finance"
    pdf_hit = next(h for h in hits if h.document == "report.pdf" and "forecasts" in h.text)
    assert pdf_hit.page == 2


async def test_search_scoped_to_documents_and_top_k(kb):
    a, _ = await kb.ingest("notes.md", MD)
    await kb.ingest("other.txt", b"Revenue is discussed here too.")
    hits = await kb.search("revenue", document_ids=[a.id])
    assert {h.document for h in hits} == {"notes.md"}
    assert len(await kb.search("revenue", top_k=1)) == 1


async def test_search_empty_kb(kb):
    assert await kb.search("anything") == []


async def test_list_documents(kb):
    await kb.ingest("notes.md", MD)
    assert [d.name for d in await kb.list_documents()] == ["notes.md"]


# --- tool + API ---
async def test_kb_search_tool(kb):
    await kb.ingest("notes.md", MD)
    ctx = ToolContext(extras={"kb": kb})
    out = await default_registry().call("kb_search", {"query": "warehouse logistics"}, ctx)
    assert out["result"][0]["document"] == "notes.md" and "chunk_id" in out["result"][0]
    assert "not available" in (await default_registry().call("kb_search", {"query": "xx"}, ToolContext()))["error"]


def test_every_pack_tool_is_registered():
    assert default_registry().names() == ALL_TOOL_NAMES


async def test_upload_endpoint(kb):
    app = FastAPI()
    app.include_router(documents.router)
    app.state.kb = kb
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post("/documents", files={"file": ("n.md", MD)})
        assert r.status_code == 200 and r.json()["cached"] is False
        assert (await c.post("/documents", files={"file": ("n.md", MD)})).json()["cached"] is True
        assert (await c.post("/documents", files={"file": ("x.exe", b"hi")})).status_code == 422
        assert [d["name"] for d in (await c.get("/documents")).json()] == ["n.md"]

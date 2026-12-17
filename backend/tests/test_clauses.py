import io

import docx
import pymupdf
import pytest

from app.knowledge.clauses import Block, segment_blocks
from app.knowledge.parse import IngestError, parse_document


def seg(*blocks):
    return segment_blocks([Block(p, t) for p, t in blocks])


def labels(segs):
    return [s["heading"] for s in segs]


# ---------- pure segmentation ----------
def test_numbered_headings_and_clauses_get_section_labels():
    s = seg((1, "12. Termination"),
            (1, "12.1 Either party may terminate this Agreement on 60 days written notice."),
            (1, "12.2 The Customer may terminate immediately if the Supplier is in material breach."))
    assert labels(s) == ["§12 Termination", "§12.1 Termination", "§12.2 Termination"]
    assert "60 days" in s[1]["text"] and s[1]["text"].startswith("12.1 Either")     # text stays verbatim


def test_article_headings():
    s = seg((1, "ARTICLE IV Fees and Payment"), (1, "The Customer shall pay all invoices within thirty days."))
    assert labels(s) == ["Article IV Fees and Payment"]
    assert "thirty days" in s[0]["text"]


def test_sub_items_stay_inside_their_clause():
    s = seg((1, "5. Confidentiality"), (1, "5.1 Each party shall:"), (1, "(a) keep the information secret;"), (1, "(b) use it only for this Agreement."))
    assert labels(s) == ["§5 Confidentiality", "§5.1 Confidentiality"]
    assert "(a) keep" in s[1]["text"] and "(b) use" in s[1]["text"]


@pytest.mark.parametrize("line", [
    "482 million euros was the revenue in 2025 and it grew strongly again.",   # number then lowercase: not a clause
    "2025 revenue grew by twelve percent.",
    "3 days per week of remote work are allowed.",
])
def test_ordinary_sentences_starting_with_numbers_are_not_clauses(line):
    assert labels(seg((1, line))) == [None]


def test_clause_that_runs_onto_the_next_page_keeps_the_true_page_of_each_part():
    s = seg((1, "9. Liability"), (1, "9.1 The total liability of either party shall not exceed the fees paid."),
            (2, "and shall in no event include loss of profit."), (2, "9.2 Nothing limits liability for fraud."))
    assert [(x["heading"], x["page"]) for x in s] == [("§9 Liability", 1), ("§9.1 Liability", 1), ("§9.1 Liability", 2), ("§9.2 Liability", 2)]


def test_text_before_any_clause_has_no_heading():
    assert labels(seg((1, "SERVICES AGREEMENT between Acme Ltd and Beta Ltd"), (1, "1. Definitions"))) == [None, "§1 Definitions"]


def test_docx_style_headings_win():
    s = segment_blocks([Block(None, "Termination", is_heading=True), Block(None, "Either party may leave on 60 days notice.")])
    assert labels(s) == ["Termination"]


# ---------- real PDF ----------
def contract_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 60
    for text in ["12. Termination",
                 "12.1 Either party may terminate this Agreement for convenience on 60 days written notice to the other party.",
                 "12.2 Either party may terminate immediately if the other commits a material breach that is not remedied in 30 days."]:
        page.insert_textbox(pymupdf.Rect(60, y, 535, y + 70), text, fontsize=11)
        y += 80
    page2 = doc.new_page()
    page2.insert_textbox(pymupdf.Rect(60, 60, 535, 130), "13. Governing Law", fontsize=11)
    page2.insert_textbox(pymupdf.Rect(60, 140, 535, 210), "13.1 This Agreement is governed by the laws of England and Wales.", fontsize=11)
    return doc.tobytes()


def test_pdf_blocks_become_labelled_clause_segments_with_pages():
    segs = parse_document("msa.pdf", contract_pdf())
    got = [(s["heading"], s["page"]) for s in segs]
    assert got == [("§12 Termination", 1), ("§12.1 Termination", 1), ("§12.2 Termination", 1),
                   ("§13 Governing Law", 2), ("§13.1 Governing Law", 2)]
    assert "60 days written notice" in segs[1]["text"]


# ---------- real DOCX ----------
def contract_docx() -> bytes:
    d = docx.Document()
    d.add_heading("Termination", level=1)
    d.add_paragraph("Either party may terminate this Agreement on 60 days written notice.")
    d.add_heading("Fees", level=1)
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Plan", "Monthly fee"
    t.cell(1, 0).text, t.cell(1, 1).text = "Standard", "EUR 1,200"
    buf = io.BytesIO(); d.save(buf)
    return buf.getvalue()


def test_docx_headings_paragraphs_and_tables():
    segs = parse_document("msa.docx", contract_docx())
    assert labels(segs) == ["Termination", "Fees"]
    assert "60 days" in segs[0]["text"] and segs[0]["page"] is None
    assert "Standard | EUR 1,200" in segs[1]["text"]


def test_corrupt_docx_is_a_readable_error():
    with pytest.raises(IngestError, match="cannot read DOCX"):
        parse_document("bad.docx", b"this is not a zip file")


def test_plain_text_contract_gets_clause_labels():
    txt = b"1. Definitions\n\n1.1 Business Day means a day other than a weekend.\n\n2. Term\n\n2.1 This Agreement lasts for two years."
    assert labels(parse_document("c.txt", txt)) == ["§1 Definitions", "§1.1 Definitions", "§2 Term", "§2.1 Term"]


# ---------- ingestion: context for the embedder, verbatim text for storage ----------
async def test_embedding_gets_the_clause_heading_but_storage_stays_verbatim(kb):
    doc, _ = await kb.ingest("msa.pdf", contract_pdf())
    sent = [t for batch in kb.embed_calls for t in batch]
    assert any("§12.1 Termination\n12.1 Either party may terminate" in t for t in sent)
    from sqlalchemy import select

    from app.db.models import Chunk
    async with kb.sessions() as s:
        rows = (await s.execute(select(Chunk).where(Chunk.document_id == doc.id))).scalars().all()
    assert {r.heading for r in rows} >= {"§12.1 Termination", "§13.1 Governing Law"}
    assert all(not r.text.startswith("§") for r in rows)          # the heading was NOT baked into the stored text


async def test_search_finds_the_clause_by_its_label_context(kb):
    await kb.ingest("msa.pdf", contract_pdf())
    hits = await kb.search("How much notice is needed to terminate for convenience?", top_k=3)
    assert hits[0].heading == "§12.1 Termination" and "60 days" in hits[0].text and hits[0].page == 1


async def test_docx_upload_through_the_knowledge_base(kb):
    doc, cached = await kb.ingest("msa.docx", contract_docx())
    assert not cached and doc.mime.endswith("wordprocessingml.document")
    hits = await kb.search("monthly fee standard plan", top_k=2)
    assert any("EUR 1,200" in h.text for h in hits)

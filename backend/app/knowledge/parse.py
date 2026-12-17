"""Turn an uploaded file into segments: {page, heading, text}. Chunks never cross segments."""
import io
import re
import tempfile
import unicodedata
from pathlib import Path

from app.knowledge.clauses import Block, segment_blocks
from app.tools.pdf_parse import pdf_blocks

HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
SUPPORTED = {".pdf", ".txt", ".md", ".docx"}


class IngestError(Exception):
    pass


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _by_markdown_headings(text: str) -> list[dict]:
    segs, heading, buf = [], None, []

    def flush():
        body = "\n".join(buf).strip()
        if body:
            segs.append({"page": None, "heading": heading, "text": body})
        buf.clear()

    for line in text.splitlines():
        m = HEADING.match(line)
        if m:
            flush()
            heading = m.group(2)
        else:
            buf.append(line)
    flush()
    return segs


def _docx_blocks(data: bytes) -> list[Block]:
    import docx  # python-docx

    try:
        d = docx.Document(io.BytesIO(data))
    except Exception as e:
        raise IngestError(f"cannot read DOCX: {e}") from e
    # Paragraphs and tables in document order. Note: Word's automatic list numbers are not stored in the text,
    # so auto-numbered clauses are cited by their heading text rather than by number.
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    blocks: list[Block] = []
    for child in d.element.body.iterchildren():
        if child.tag.endswith("}p"):
            p = Paragraph(child, d)
            style = (p.style.name if p.style is not None else "") or ""
            if p.text.strip():
                blocks.append(Block(None, p.text, is_heading=style.startswith(("Heading", "Title"))))
        elif child.tag.endswith("}tbl"):
            rows = [" | ".join(c.text.strip() for c in row.cells) for row in Table(child, d).rows]
            if any(r.strip(" |") for r in rows):
                blocks.append(Block(None, "\n".join(rows)))
    return blocks


def parse_document(filename: str, data: bytes) -> list[dict]:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED:
        raise IngestError(f"unsupported file type '{ext or filename}'; use PDF, DOCX, TXT or MD")
    if ext == ".pdf":
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(data)
            f.flush()
            blocks = [Block(page, text) for page, text in pdf_blocks(Path(f.name))]
        segs = segment_blocks(blocks)
    elif ext == ".docx":
        segs = segment_blocks(_docx_blocks(data))
    else:
        text = _decode(data)
        if ext == ".md" or any(HEADING.match(line) for line in text.splitlines()):
            segs = _by_markdown_headings(text)
        else:  # plain text: paragraphs, with clause detection for numbered contracts
            segs = segment_blocks([Block(None, p) for p in re.split(r"\n\s*\n", text) if p.strip()])
    # NFKC folds PDF ligatures ("ﬁ" -> "fi") so words are searchable and quotes can match; the rest of the text is untouched
    segs = [{**s, "text": unicodedata.normalize("NFKC", s["text"]),
             "heading": unicodedata.normalize("NFKC", s["heading"]) if s["heading"] else None} for s in segs if s["text"].strip()]
    if not segs:
        raise IngestError("no extractable text (scanned PDFs are not supported yet)")
    return segs

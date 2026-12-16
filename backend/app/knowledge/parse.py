"""Turn an uploaded file into segments: {page, heading, text}. Chunks never cross segments."""
import re
import tempfile
from pathlib import Path

from app.tools.pdf_parse import parse_pdf

HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
SUPPORTED = {".pdf", ".txt", ".md"}


class IngestError(Exception):
    pass


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _by_headings(text: str) -> list[dict]:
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


def parse_document(filename: str, data: bytes) -> list[dict]:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED:
        raise IngestError(f"unsupported file type '{ext or filename}'; use PDF, TXT or MD")
    if ext == ".pdf":
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(data)
            f.flush()
            pages = parse_pdf(Path(f.name))
        segs = [{"page": p["page"], "heading": None, "text": p["text"]} for p in pages if p["text"]]
    else:
        segs = _by_headings(_decode(data))
    if not segs:
        raise IngestError("no extractable text (scanned PDFs are not supported yet)")
    return segs

from pathlib import Path

import pymupdf
from pydantic import BaseModel, Field

from app.tools.registry import Tool, ToolContext, ToolError

MAX_CHARS = 30_000


def parse_pdf(path: Path) -> list[dict]:
    """Return [{page, text}] (1-based pages). Shared with knowledge ingestion."""
    try:
        with pymupdf.open(path) as doc:
            return [{"page": i + 1, "text": p.get_text().strip()} for i, p in enumerate(doc)]
    except Exception as e:
        raise ToolError(f"cannot read PDF: {e}") from e


def pdf_blocks(path: Path) -> list[tuple[int, str]]:
    """[(page, block text)] in reading order. Blocks keep paragraphs apart, which clause detection needs."""
    try:
        with pymupdf.open(path) as doc:
            return [(i + 1, b[4].strip()) for i, p in enumerate(doc) for b in p.get_text("blocks", sort=True) if b[6] == 0 and b[4].strip()]
    except Exception as e:
        raise ToolError(f"cannot read PDF: {e}") from e


class PdfArgs(BaseModel):
    file: str = Field(description="File name of an uploaded PDF")
    first_page: int = Field(1, ge=1)
    last_page: int | None = Field(None, ge=1, description="Defaults to the last page")


def _safe_path(ctx: ToolContext, name: str) -> Path:
    root = ctx.upload_dir.resolve()
    p = (root / name).resolve()
    if root not in p.parents:  # blocks ../ and absolute paths
        raise ToolError("file must be inside the uploads folder")
    if not p.is_file():
        raise ToolError(f"file '{name}' not found")
    return p


async def _run(a: PdfArgs, ctx: ToolContext) -> dict:
    pages = parse_pdf(_safe_path(ctx, a.file))
    last = a.last_page or len(pages)
    chosen = [p for p in pages if a.first_page <= p["page"] <= last]
    text = "\n\n".join(f"[page {p['page']}]\n{p['text']}" for p in chosen)
    truncated = len(text) > MAX_CHARS
    return {"total_pages": len(pages), "text": text[:MAX_CHARS], "truncated": truncated}


pdf_parse = Tool("pdf_parse", "Extract the text of an uploaded PDF, with page markers.", PdfArgs, _run)

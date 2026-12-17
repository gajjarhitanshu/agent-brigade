"""Export a served run as Markdown or PDF. Pure functions of (run, pack, events): no model, no network."""
import re
import tempfile
from datetime import UTC, datetime

import markdown as md
import pymupdf

from app.engine.state import CHUNK_TAG

PDF_CSS = """
body { font-family: sans-serif; font-size: 10.5pt; line-height: 1.35; color: #111; }
h1 { font-size: 18pt; margin: 0 0 6pt 0; }
h2 { font-size: 13pt; margin: 14pt 0 4pt 0; border-bottom: 1px solid #999; }
p { margin: 0 0 6pt 0; }
blockquote { margin: 3pt 0 8pt 14pt; padding-left: 8pt; border-left: 3px solid #888; color: #333; font-style: italic; }
table { border-collapse: collapse; margin: 4pt 0 8pt 0; }
th, td { border: 1px solid #999; padding: 2pt 5pt; font-size: 9pt; text-align: left; }
th { background-color: #eee; }
li { margin: 0 0 3pt 0; }
code { font-size: 8.5pt; }
.warn { color: #a40000; font-weight: bold; }
"""


def number_citations(answer: str, sources: list[dict]) -> str:
    """Replace [chunk:<uuid>] by [n], n = position in the sources table. Unknown ids are left as they are."""
    index = {s["chunk_id"].lower(): i for i, s in enumerate(sources, 1)}
    return CHUNK_TAG.sub(lambda m: f"[{index[m.group(1).lower()]}]" if m.group(1).lower() in index else m.group(0), answer)


def _cell(s: object) -> str:
    return str(s if s not in (None, "") else "-").replace("|", "\\|").replace("\n", " ")


def build_markdown(run, pack, events) -> str:
    r = run.result
    rejections = [e for e in events if e.type == "review.rejected"]
    models = sorted({e.payload.get("model") for e in events if e.type == "plan.created" and e.payload.get("model")})
    local = bool(models) and all(m.startswith("ollama") for m in models)
    quotes_bad = r.get("unverified_quotes", 0)
    if r["flagged"]:
        status = "**FLAGGED: the manager could not fully verify this answer after the allowed retries.**" + (
            f" {quotes_bad} quotation(s) could not be confirmed and are marked UNVERIFIED." if quotes_bad else "")
    else:
        status = "Passed the manager's review" + (f" after {len(rejections)} correction(s)." if rejections else " first time.")
    when = run.created_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC") if run.created_at else ""
    out = [f"# {pack.name}: answer", ""]
    if r.get("disclaimer"):
        out += [f"> {r['disclaimer']}", ""]
    out += [f"**Question:** {run.question}", "",
            f"**Date:** {when} &nbsp;·&nbsp; **Run:** {run.id}", "",
            f"**Status:** {status}", ""]
    if models:
        out += [f"**Models:** {', '.join(models)}" + (" (all on this computer; nothing was sent to a third party)" if local else ""), ""]
    out += ["---", "", number_citations(r["raw_answer"].strip(), r["sources"]), ""]
    out += ["## Sources", ""]
    if r["sources"]:
        out += ["| # | Document | Clause | Page | Chunk id |", "|---|---|---|---|---|"]
        out += [f"| {i} | {_cell(s['document'])} | {_cell(s.get('heading'))} | {_cell(s.get('page'))} | `{s['chunk_id']}` |"
                for i, s in enumerate(r["sources"], 1)]
    else:
        out += ["No sources were cited."]
    out += ["", "## Review", ""]
    out += [f"- Result: {'flagged' if r['flagged'] else 'passed'}; corrections requested: {len(rejections)}."]
    for e in rejections:
        out.append(f"  - {' '.join(str(e.payload.get('reason', '')).split())[:220]}")
    b = r["bill"]
    out += ["", "## The bill", "", "| Agent | Role | Tokens | Time (s) |", "|---|---|---|---|"]
    out += [f"| {a['agent_id']} | {a['role']} | {a['tokens']:,} | {a['duration_ms'] / 1000:.1f} |" for a in b["agents"]]
    out += [f"| **Total** | | **{b['tokens']:,}** | **{b['duration_ms'] / 1000:.1f}** |", ""]
    if r.get("disclaimer"):
        out += ["---", "", f"*{r['disclaimer']}*", ""]
    return "\n".join(out)


def _safe_html(markdown_text: str) -> str:
    """Model output is untrusted: neutralise any raw HTML before it reaches the PDF renderer ('>' stays, blockquotes need it)."""
    body = md.markdown(markdown_text.replace("<", "&lt;"), extensions=["tables", "sane_lists"])
    return re.sub(r"(\[UNVERIFIED QUOTE[^\]]*\])", r'<span class="warn">\1</span>', body)


def build_pdf(markdown_text: str, footer: str = "") -> bytes:
    story = pymupdf.Story(html=_safe_html(markdown_text), user_css=PDF_CSS)
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        writer = pymupdf.DocumentWriter(f.name)
        more = 1
        while more:
            dev = writer.begin_page(pymupdf.paper_rect("a4"))
            more, _ = story.place(pymupdf.Rect(54, 54, 541, 770))
            story.draw(dev)
            writer.end_page()
        writer.close()
        doc = pymupdf.open(f.name)
        n = len(doc)
        for i, page in enumerate(doc, 1):
            page.insert_text((54, 812), f"{footer}  |  page {i} of {n}".strip(" |"), fontsize=8, color=(0.4, 0.4, 0.4))
        data = doc.tobytes(garbage=3, deflate=True)
        doc.close()
    return data


def filename(run, pack, ext: str) -> str:
    stamp = (run.created_at or datetime.now(UTC)).strftime("%Y%m%d")
    slug = re.sub(r"[^a-z0-9]+", "-", pack.id.lower()).strip("-")
    return f"{slug}-{stamp}-{str(run.id)[:8]}.{ext}"


__all__ = ["build_markdown", "build_pdf", "filename", "number_citations"]

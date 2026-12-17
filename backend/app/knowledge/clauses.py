"""Clause-aware segmentation for contracts and policies.

Input: reading-order blocks (a PDF text block, a DOCX paragraph, a TXT paragraph).
Output: segments {page, heading, text}; the heading is the clause label ("§12.3 Termination", "Article IV Fees"),
so citations can say where in the document a passage is. Never rewrites the text: quotes must stay verbatim.
"""
import re
from dataclasses import dataclass

# "12. Termination", "12.3 Either party may ...", "3) Notice"
NUMBERED = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3})[.)]?\s+([\"“‘'(\[]?[A-Z].*)$", re.DOTALL)   # definitions open with a quote: 1.1 "Services" means
# "ARTICLE IV Fees", "Section 5: Payment"
ARTICLE = re.compile(r"^(ARTICLE|Article|SECTION|Section)\s+([IVXLC]+|\d{1,2})\b[.:\-–]?\s*(.*)$", re.DOTALL)
MAX_HEADING_CHARS = 70


@dataclass
class Block:
    page: int | None
    text: str
    is_heading: bool = False   # DOCX paragraph in a Heading style


def _norm(text: str) -> str:
    return " ".join(text.split())


def _is_title(rest: str) -> bool:
    """A short line without sentence punctuation at the end reads as a heading, not a clause body."""
    return len(rest) <= MAX_HEADING_CHARS and not rest.rstrip().endswith((".", ";", ",", ":"))


def split_block(text: str) -> list[str]:
    """A text block can hold several paragraphs (blank line between) or a heading glued to its first clause.
    Split at blank lines, and before a line that unmistakably starts a clause ("6.2 Either...", "12. Termination").
    A wrapped line such as "40 million euros" is not split: clause starts need a dotted number or a short title."""
    parts: list[str] = []
    for chunk in re.split(r"\n\s*\n", text):
        cur: list[str] = []
        for line in chunk.splitlines():
            m = NUMBERED.match(line.strip())
            starts = bool(m) and (("." in m.group(1)) or _is_title(m.group(2)))
            if starts and cur:
                parts.append("\n".join(cur))
                cur = []
            cur.append(line)
        if cur:
            parts.append("\n".join(cur))
    return [p for p in parts if p.strip()]


def segment_blocks(blocks: list[Block]) -> list[dict]:
    segs: list[dict] = []
    titles: dict[str, str] = {}       # clause number -> title ("12" -> "Termination")
    cur: dict | None = None

    def start(label: str | None, block: Block, text: str):
        nonlocal cur
        cur = {"page": block.page, "heading": label, "parts": [text]}
        segs.append(cur)

    def parent_title(num: str) -> str:
        parts = num.split(".")
        while parts:
            t = titles.get(".".join(parts))
            if t:
                return t
            parts.pop()
        return ""

    expanded = [sub for b in blocks for sub in ([b] if b.is_heading else
                [Block(b.page, part) for part in split_block(b.text)])]
    for b in expanded:
        text = b.text.strip()
        if not text:
            continue
        flat = _norm(text)
        if b.is_heading:
            titles[flat] = flat
            start(flat, b, text)
            continue
        m = NUMBERED.match(flat)
        a = ARTICLE.match(flat)
        if m:
            num, rest = m.group(1), m.group(2)
            if _is_title(rest):                         # "12. Termination": a heading line
                titles[num] = rest
                start(f"§{num} {rest}", b, text)
            else:                                       # "12.3 Either party may ...": a clause
                pt = parent_title(num)
                start(f"§{num} {pt}".strip(), b, text)
        elif a and _is_title(a.group(3)) and len(flat) <= MAX_HEADING_CHARS + 12:
            label = f"{a.group(1).title()} {a.group(2)} {a.group(3)}".strip()
            titles[f"{a.group(1).upper()} {a.group(2)}"] = a.group(3)
            start(label, b, text)
        elif cur is not None and cur["page"] != b.page and b.page is not None:
            start(cur["heading"], b, text)              # same clause continues on the next page: new segment, true page
        elif cur is not None:
            cur["parts"].append(text)
        else:
            start(None, b, text)
    return [{"page": s["page"], "heading": s["heading"], "text": "\n\n".join(s["parts"])} for s in segs]

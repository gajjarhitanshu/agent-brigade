"""Deterministic quote verification. A quoted passage cited as [chunk:<id>] must appear word for word in that chunk.

Why code and not the reviewing model: in legal text a misquoted clause is the worst failure, and a small model
will happily agree that a paraphrase 'looks right'. Matching is forgiving only about typography (case, quote
marks, dashes, whitespace, markdown emphasis) and allows '...' for omitted text; it never accepts changed words.
"""
import re
import unicodedata
from dataclasses import dataclass

MIN_VERIFY_CHARS = 12      # shorter quoted strings are defined terms ("Services"), not quotations
MIN_UNCITED_CHARS = 25     # a long quotation with no [chunk:] tag cannot be checked, so it is a problem
MIN_FRAGMENT_CHARS = 4

QUOTED = re.compile(rf"“([^”]{{{MIN_VERIFY_CHARS},800}})”|\"([^\"]{{{MIN_VERIFY_CHARS},800}})\"")
# after the closing quote: optional punctuation, optional "(§12.1, page 7)", then the chunk tag
TAG_AFTER = re.compile(r"^[\s,.;:)\]]*(?:\([^)\n]{0,80}\)[\s,.;:]*)?\[chunk:\s*([^\]]+?)\s*\]", re.IGNORECASE)
ELLIPSIS = re.compile(r"\[\s*(?:\.\.\.|…)\s*\]|\.\.\.|…")


@dataclass(frozen=True)
class Quote:
    text: str
    chunk_id: str | None
    start: int
    end: int


@dataclass(frozen=True)
class QuoteProblem:
    quote: str
    chunk_id: str | None
    reason: str          # 'not_in_chunk' | 'uncited' | 'unknown_chunk'
    start: int = -1
    end: int = -1


def normalize(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    s = s.replace(" ", " ").replace("\u200b", "")
    s = re.sub(r"[‘’‚′`´]", "'", s)
    s = re.sub(r"[“”„″]", '"', s)
    s = re.sub(r"[‐‑‒–—―−]", "-", s)
    s = re.sub(r"[*_]{1,3}", "", s)                    # markdown emphasis inside a quote
    return " ".join(s.split()).casefold()


def extract_quotes(answer: str) -> list[Quote]:
    out = []
    for m in QUOTED.finditer(answer):
        text = m.group(1) or m.group(2)
        tag = TAG_AFTER.match(answer[m.end():m.end() + 140])
        out.append(Quote(text, tag.group(1).strip().lower() if tag else None, m.start(), m.end()))
    return out


def _found(quote: str, chunk: str) -> bool:
    """Every fragment (split at ellipses) appears in the chunk, in order."""
    hay, pos = normalize(chunk), 0
    frags = [normalize(f).strip(" .,;:") for f in ELLIPSIS.split(quote)]
    frags = [f for f in frags if len(f) >= MIN_FRAGMENT_CHARS]
    if not frags:
        return False
    for f in frags:
        i = hay.find(f, pos)
        if i < 0:
            return False
        pos = i + len(f)
    return True


def verify_quotes(answer: str, chunks: dict[str, str]) -> list[QuoteProblem]:
    """`chunks` maps chunk id -> chunk text. Returns every quote that cannot be confirmed."""
    problems = []
    for q in extract_quotes(answer):
        if q.chunk_id is None:
            if len(normalize(q.text)) >= MIN_UNCITED_CHARS:
                problems.append(QuoteProblem(q.text, None, "uncited", q.start, q.end))
        elif q.chunk_id not in chunks:
            problems.append(QuoteProblem(q.text, q.chunk_id, "unknown_chunk", q.start, q.end))
        elif not _found(q.text, chunks[q.chunk_id]):
            problems.append(QuoteProblem(q.text, q.chunk_id, "not_in_chunk", q.start, q.end))
    return problems


def mark_unverified(answer: str, problems: list[QuoteProblem]) -> str:
    """Used when the answer must be served although a quote failed: nobody may mistake it for a real quotation."""
    for p in sorted(problems, key=lambda p: p.start, reverse=True):
        if p.start >= 0:
            answer = answer[:p.start] + f"[UNVERIFIED QUOTE, NOT FOUND IN THE CITED CLAUSE: {p.quote}]" + answer[p.end:]
    return answer


def describe(problems: list[QuoteProblem], chunks: dict[str, str], limit: int = 3, chunk_chars: int = 500) -> str:
    """Rejection text for the writer: what failed and what the cited chunk actually says."""
    lines = ["Some quotations are not word for word in the clause they cite:"]
    for i, p in enumerate(problems[:limit], 1):
        if p.reason == "uncited":
            lines.append(f'{i}. "{p.quote[:160]}" has no [chunk:<id>] after it. Cite the chunk it comes from, or remove the quotation marks.')
        elif p.reason == "unknown_chunk":
            lines.append(f'{i}. "{p.quote[:160]}" cites {p.chunk_id}, which was not retrieved.')
        else:
            actual = " ".join(chunks.get(p.chunk_id or "", "").split())[:chunk_chars]
            lines.append(f'{i}. "{p.quote[:160]}" [chunk:{p.chunk_id}] is not in that chunk. The chunk says: "{actual}"')
    if len(problems) > limit:
        lines.append(f"(and {len(problems) - limit} more)")
    lines.append("Copy quoted text exactly from the chunk, or paraphrase WITHOUT quotation marks. If the documents contain no clause "
                 "that says this, do not invent one: write NOT FOUND IN THE DOCUMENTS instead.")
    return "\n".join(lines)

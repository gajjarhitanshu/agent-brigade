"""Paragraph-based chunking: ~500-800 tokens (1 token ~ 4 chars), 80-token overlap."""
import re

CHARS_PER_TOKEN = 4
TARGET = 650 * CHARS_PER_TOKEN
MAX = 800 * CHARS_PER_TOKEN
OVERLAP = 80 * CHARS_PER_TOKEN


def _split_long(par: str) -> list[str]:
    """Split a paragraph larger than MAX on sentence boundaries, hard-cutting as a last resort."""
    out, cur = [], ""
    for sent in re.split(r"(?<=[.!?])\s+", par):
        while len(sent) > MAX:
            if cur:
                out.append(cur)
                cur = ""
            out.append(sent[:TARGET])
            sent = sent[TARGET:]
        if cur and len(cur) + len(sent) + 1 > TARGET:
            out.append(cur)
            cur = sent
        else:
            cur = f"{cur} {sent}".strip()
    if cur:
        out.append(cur)
    return out


def _tail(text: str) -> str:
    """Last ~OVERLAP chars, starting on a word boundary."""
    if len(text) <= OVERLAP:
        return text
    t = text[-OVERLAP:]
    return t[t.find(" ") + 1:] if " " in t else t


def chunk_text(text: str) -> list[str]:
    pars: list[str] = []
    for p in re.split(r"\n\s*\n", text):
        p = p.strip()
        if p:
            pars.extend(_split_long(p) if len(p) > MAX else [p])
    chunks, cur = [], ""
    for p in pars:
        if cur and len(cur) + len(p) + 2 > TARGET:
            chunks.append(cur)
            cur = f"{_tail(cur)}\n\n{p}"
        else:
            cur = f"{cur}\n\n{p}" if cur else p
    if cur:
        chunks.append(cur)
    return chunks


def chunk_segments(segments: list[dict]) -> list[dict]:
    out = []
    for seg in segments:
        for t in chunk_text(seg["text"]):
            out.append({"page": seg["page"], "heading": seg["heading"], "text": t})
    for i, c in enumerate(out):
        c["idx"] = i
    return out

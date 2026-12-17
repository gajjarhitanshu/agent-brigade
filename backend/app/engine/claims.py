"""Claim units: the smallest stretch of an answer that has to carry its own citation."""
import re

from app.engine.state import CHUNK_TAG, cited_ids

MIN_CLAIM_WORDS = 8
NOT_FOUND = "NOT FOUND IN THE DOCUMENTS"
EXEMPT_STARTS = ("nothing missing", "nothing is missing", "no problems", "none.", "none")
# a statement that something is ABSENT cannot carry a citation: there is no clause to point to
ABSENCE = re.compile(r"\b(?:not|never)\s+(?:\w+\s+)?(?:found|covered|specified|stated|mentioned|addressed|provided|included|explicit)\b|"
                     r"\b(?:does|do|did)\s+not\s+(?:contain|include|mention|say|specify|address|provide|cover|state)\b|"
                     r"\bno\s+(?:\w+\s+){0,3}(?:clause|provision|mention|reference)\b|\bsilent\b", re.IGNORECASE)


def units(text: str) -> list[str]:
    """Consecutive lines up to and including the first line carrying a [chunk:] tag. A location label followed
    by its quotation line is therefore one unit. Blank lines and Markdown headings end a unit."""
    out, cur = [], []
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            if cur:
                out.append(" ".join(cur))
                cur = []
            continue
        cur.append(line.strip())
        if CHUNK_TAG.search(line):
            out.append(" ".join(cur))
            cur = []
    if cur:
        out.append(" ".join(cur))
    return out


def uncited_claims(answer: str, valid_ids: set[str]) -> list[str]:
    """Units long enough to be a statement that carry no valid citation. NOT FOUND statements are exempt:
    there is nothing to cite for an absence."""
    bad = []
    for u in units(answer):
        words = len(CHUNK_TAG.sub("", u).split())
        if (words < MIN_CLAIM_WORDS or NOT_FOUND in u.upper() or ABSENCE.search(u)
                or u.lstrip("-*• ").lower().startswith(EXEMPT_STARTS)):
            continue
        if not (set(cited_ids(u)) & valid_ids):
            bad.append(u)
    return bad


NOT_FOUND_IN_TAG = re.compile(r"\[\s*chunk\s*:\s*not found in the documents\s*\]", re.IGNORECASE)
# "is assumed to be", "we assume that", "presumably": the answer admits it rests on a guess
ASSUMPTION = re.compile(r"\b(?:is|are|was|were|been|be|being)\s+(?:\w+\s+)?assumed\b|\b(?:i|we)\s+assume\b|\bassum(?:es|ing)\s+(?:that|the)\b|"
                        r"\bpresum(?:ably|ed|ing)\b|\bit is assumed\b|\bassumption\s+(?:that|is|was)\b", re.IGNORECASE)


def clean_not_found_tags(text: str) -> str:
    """`[chunk:NOT FOUND IN THE DOCUMENTS]` is the marker typed inside a citation. The meaning is clear, so write the marker plainly."""
    return NOT_FOUND_IN_TAG.sub(NOT_FOUND, text)


def assumption_phrases(answer: str) -> list[str]:
    """Sentences admitting an assumption, ignoring anything inside quotation marks (a contract may itself say 'deemed assumed')."""
    from app.engine.quotes import QUOTED
    bare = QUOTED.sub(" ", answer)
    return [" ".join(s.split())[:200] for s in re.split(r"(?<=[.!?])\s+|\n+", bare) if ASSUMPTION.search(s)]

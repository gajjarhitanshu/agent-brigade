"""Claim units: the smallest stretch of an answer that has to carry its own citation."""
from app.engine.state import CHUNK_TAG, cited_ids

MIN_CLAIM_WORDS = 8
NOT_FOUND = "NOT FOUND IN THE DOCUMENTS"
EXEMPT_STARTS = ("nothing missing", "no problems", "none.", "none")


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
        if words < MIN_CLAIM_WORDS or NOT_FOUND in u.upper() or u.lstrip("-*• ").lower().startswith(EXEMPT_STARTS):
            continue
        if not (set(cited_ids(u)) & valid_ids):
            bad.append(u)
    return bad

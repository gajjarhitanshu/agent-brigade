"""Deterministic grading of one served answer against the demo pack's review checklist."""
import re

from app.engine.state import CHUNK_TAG, cited_ids

MIN_WORDS = 6  # shorter fragments ("The answer is:") are not factual claims


def sentences(text: str) -> list[str]:
    """Split into sentences; a fragment that is only citation tags belongs to the sentence before it."""
    text = re.sub(r"^#+\s.*$", "", text, flags=re.MULTILINE)  # markdown headings
    out: list[str] = []
    for part in re.split(r"(?<=[.!?])\s+|\n+", text):
        part = part.strip()
        if not part:
            continue
        if out and not CHUNK_TAG.sub("", part).strip(" .;,"):
            out[-1] += " " + part
        else:
            out.append(part)
    return out


def grade(*, raw_answer: str, sources: list[dict], expect: list[str], doc: str,
          flagged: bool, gave_up: bool) -> dict[str, tuple[bool, str]]:
    valid = {s["chunk_id"] for s in sources}
    low = raw_answer.lower()
    missing = [e for e in expect if e.lower() not in low]
    right_doc = any(s["document"] == doc for s in sources)
    answers = (not missing and right_doc,
               "ok" if not missing and right_doc else
               (f"missing facts {missing}" if missing else f"no cited source from {doc}"))

    uncited = [s for s in sentences(raw_answer)
               if len(CHUNK_TAG.sub("", s).split()) >= MIN_WORDS and not (set(cited_ids(s)) & valid)]
    cited = (not uncited and bool(valid), "ok" if not uncited and valid else
             (f"{len(uncited)} uncited claim(s): {uncited[0][:80]!r}" if uncited else "no valid citations"))

    consistent = (not flagged and not gave_up, "ok" if not flagged and not gave_up else "review never passed")
    return {"answers_the_question": answers, "every_claim_cited": cited, "no_contradictions": consistent}


# ---------- contract_qa ----------
NOT_FOUND = "not found in the documents"
NOT_FOUND_PHRASES = re.compile(r"does not (contain|include|mention|say|specify|address|provide)|do not (contain|include|say|specify)|"
                               r"no [\w\s-]{0,30}(clause|provision|mention)|not (found|addressed|covered|specified|stated)|is silent", re.IGNORECASE)
SECTIONS = ("short answer", "key clauses", "risks and gaps", "not found in the documents")


def units(text: str) -> list[str]:
    """Claim units: consecutive lines up to and including the first line that carries a [chunk:] tag.
    A location label followed by its quotation line is therefore one unit."""
    out, cur = [], []
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            if cur:
                out.append(" ".join(cur)); cur = []
            continue
        cur.append(line.strip())
        if CHUNK_TAG.search(line):
            out.append(" ".join(cur)); cur = []
    if cur:
        out.append(" ".join(cur))
    return out


def grade_contract(*, raw_answer: str, sources: list[dict], question: dict, flagged: bool, gave_up: bool,
                   unverified_quotes: int, independent_quote_problems: int) -> dict[str, tuple[bool, str]]:
    low = " ".join(raw_answer.lower().split())
    # statements only: a section HEADING called "Not found in the documents" is not a statement that something was not found
    body = "\n".join(line for line in raw_answer.splitlines() if not line.lstrip().startswith("#"))
    body_low = " ".join(body.lower().split())
    valid = {s["chunk_id"] for s in sources}
    not_found_stated = NOT_FOUND in body_low
    claims = [u for u in units(raw_answer) if len(CHUNK_TAG.sub("", u).split()) >= 8 and NOT_FOUND not in u.lower()
              and not u.lstrip().lower().startswith(("nothing missing", "no problems"))]
    uncited = [u for u in claims if not (set(cited_ids(u)) & valid)]

    if question.get("not_found"):
        ok = (not_found_stated or bool(NOT_FOUND_PHRASES.search(body))) and unverified_quotes == 0
        answers = (ok, "ok: says the documents do not contain it" if ok else "did not say the documents lack it (or invented a quote)")
        cited = (True, "n/a (nothing exists to cite)")
    else:
        missing = [g[0] for g in question["expect"] if not any(alt.lower() in low for alt in g)]
        docs_cited = {s["document"] for s in sources}
        missing_docs = [d for d in question["docs"] if d not in docs_cited]
        answers = (not missing and not missing_docs,
                   "ok" if not missing and not missing_docs else
                   f"missing facts {missing}" if missing else f"no cited source from {missing_docs}")
        cited = (not uncited and bool(valid), "ok" if not uncited and valid else
                 f"{len(uncited)} uncited claim(s): {uncited[0][:80]!r}" if uncited else "no valid citations")

    bad = unverified_quotes + independent_quote_problems
    quotes = (bad == 0, "ok" if bad == 0 else f"{unverified_quotes} unverified by the engine, {independent_quote_problems} by the independent re-check")
    gaps = (not_found_stated or "nothing missing" in body_low,
            "ok" if (not_found_stated or "nothing missing" in body_low) else "no statement about what the documents do not cover")
    sections = [s for s in SECTIONS if s not in low]
    structure = (not sections, "ok" if not sections else f"missing sections {sections}")
    settled = (not flagged and not gave_up, "ok" if not flagged and not gave_up else "review never passed (flagged)")
    return {"answers_the_question": answers, "every_claim_cited": cited, "quotes_are_verbatim": quotes,
            "says_what_is_not_in_the_documents": gaps, "answer_structure": structure, "review_passed": settled}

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

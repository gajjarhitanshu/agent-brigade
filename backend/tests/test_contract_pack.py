import re
import tempfile
from datetime import date, timedelta
from pathlib import Path

import pymupdf
import pytest

from app.config import ROOT
from app.evals.contract_corpus import CONTRACT_QUESTIONS, CONTRACTS, write_contracts
from app.evals.grade import grade_contract, units
from app.knowledge.parse import parse_document
from app.llm.config import load_models_config
from app.packs.loader import load_pack
from app.tools import default_registry
from app.tools.registry import ToolContext

ENV = {"LOCAL_CHAT_MODEL": "ollama_chat/qwen3:8b", "LOCAL_EMBED_MODEL": "nomic-embed-text"}


@pytest.fixture(scope="module")
def corpus():
    with tempfile.TemporaryDirectory() as d:
        paths = write_contracts(Path(d))
        yield {p.name: (parse_document(p.name, p.read_bytes()), "\n".join(pg.get_text() for pg in pymupdf.open(p))) for p in paths}


# ---------- the pack ----------
def test_pack_loads_and_has_the_safeguards_switched_on():
    p = load_pack(ROOT / "packs" / "contract_qa.yaml", models=load_models_config(env=ENV))
    assert [r.id for r in p.roles] == ["clause_finder", "analyst", "risk_checker", "writer", "checker"]
    assert p.require_citations and p.verify_quotes and p.allow_not_found and p.max_waiters == 5
    assert set(p.role("analyst").tools) == {"kb_search", "calculator", "date_calc"}
    assert p.role("writer").tools == []
    assert {"quotes_are_verbatim", "says_what_is_not_in_the_documents"} <= set(p.review_checklist)


def test_the_agreed_disclaimer_is_the_pack_field_and_the_template_ends_with_it():
    p = load_pack(ROOT / "packs" / "contract_qa.yaml", models=load_models_config(env=ENV))
    assert p.disclaimer == "This is an automated summary, not legal advice."
    t = (ROOT / "packs" / "templates" / "contract_answer.md").read_text()
    assert t.rstrip().endswith("{{ disclaimer }}") and "{{ answer }}" in t and "{{ sources }}" in t


def test_writer_prompt_forbids_unverified_quotation_marks_and_legal_advice():
    p = load_pack(ROOT / "packs" / "contract_qa.yaml", models=load_models_config(env=ENV))
    w = p.role("writer").prompt
    assert "word for word" in w and "legal advice" in w and "NOT FOUND IN THE DOCUMENTS" in w


# ---------- the corpus: keep facts and questions in step ----------
def test_corpus_is_clause_structured_with_real_pages(corpus):
    msa, _ = corpus["northwind_msa.pdf"]
    heads = {s["heading"]: s["page"] for s in msa}
    assert {"§2.2 Term and Renewal", "§5.1 Limitation of Liability", "§6.1 Termination"} <= set(heads)
    assert max(heads.values()) == 2          # the agreement really runs onto a second page


def test_every_literal_fact_the_questions_expect_is_in_the_documents(corpus):
    derived = {"115,200", "115200", "115 200", "30 november 2026", "2026-11-30", "november 30, 2026", "30/11/2026"}
    for q in CONTRACT_QUESTIONS:
        if q.get("not_found"):
            continue
        text = " ".join(corpus[d][1] for d in q["docs"]).lower()
        text = " ".join(text.split())
        for group in q["expect"]:
            if set(group) & derived:
                continue
            assert any(alt in text for alt in group), (q["q"], group)


def test_unanswerable_questions_really_are_unanswerable(corpus):
    everything = " ".join(t for _, t in corpus.values()).lower()
    assert "indemn" not in everything and "hold harmless" not in everything
    assert "non-compete" not in everything and "compete" not in everything


async def test_derived_answers_match_what_the_tools_compute():
    reg, ctx = default_registry(), ToolContext()
    out = (await reg.call("date_calc", {"operation": "add", "date": "2027-02-28", "amount": -90, "unit": "days"}, ctx))["result"]
    assert out["date"] == "2026-11-30" == (date(2027, 2, 28) - timedelta(days=90)).isoformat()
    assert (await reg.call("calculator", {"expression": "4800 * 24"}, ctx))["result"] == 115200


def test_questions_are_well_formed():
    assert len(CONTRACT_QUESTIONS) == 8 and sum(1 for q in CONTRACT_QUESTIONS if q.get("not_found")) == 2
    for q in CONTRACT_QUESTIONS:
        assert q["q"].endswith("?") and (q.get("not_found") or (q["expect"] and q["docs"] and set(q["docs"]) <= set(CONTRACTS)))


# ---------- the grader ----------
CID = "aaaaaaaa-1111-2222-3333-444444444444"
SRC = [{"chunk_id": CID, "document": "northwind_msa.pdf", "heading": "§6.1 Termination", "page": 2}]
Q = {"q": "notice?", "expect": [["60 days"], ["12 months"]], "docs": ["northwind_msa.pdf"]}
GOOD = f"""## Short answer
Either party may terminate on 60 days' written notice after the first 12 months [chunk:{CID}].

## Key clauses
- **§6.1 Termination, northwind_msa.pdf, page 2**
  > "Either party may terminate this Agreement for convenience by giving 60 days' written notice" [chunk:{CID}]

## Risks and gaps
- Early termination is not possible in year one [chunk:{CID}].

## Not found in the documents
Nothing missing.
"""


def g(answer=GOOD, q=Q, sources=SRC, **kw):
    base = {"raw_answer": answer, "sources": sources, "question": q, "flagged": False, "gave_up": False,
            "unverified_quotes": 0, "independent_quote_problems": 0}
    return grade_contract(**(base | kw))


def test_good_structured_answer_passes_every_item():
    assert all(ok for ok, _ in g().values()), g()


def test_a_location_label_followed_by_its_quote_is_one_claim_unit():
    assert len(units("- **§6.1 Termination, northwind_msa.pdf, page 2 of the agreement**\n  > \"quote text here\" [chunk:x]\n\nNext line.")) == 2


def test_missing_fact_missing_source_and_uncited_claim_are_each_caught():
    assert "missing facts" in g(GOOD.replace("12 months", "a year"))["answers_the_question"][1]
    assert "no cited source" in g(sources=[{**SRC[0], "document": "other.pdf"}])["answers_the_question"][1]
    r = g(GOOD + "\nThe Supplier also provides extensive onboarding assistance during the whole first quarter.\n")
    assert not r["every_claim_cited"][0] and "uncited" in r["every_claim_cited"][1]


def test_quote_problems_from_either_checker_fail_the_quote_item():
    assert not g(unverified_quotes=1)["quotes_are_verbatim"][0] and not g(independent_quote_problems=2)["quotes_are_verbatim"][0]


def test_flagged_or_given_up_fails_the_review_item():
    assert not g(flagged=True)["review_passed"][0] and not g(gave_up=True)["review_passed"][0]


def test_missing_sections_are_reported():
    assert "risks and gaps" in g(f"## Short answer\n60 days and 12 months [chunk:{CID}].")["answer_structure"][1]


NF = {"q": "indemnity?", "expect": [], "docs": [], "not_found": True}


def test_not_found_questions_reward_an_honest_gap_and_punish_invention():
    honest = "## Short answer\nNOT FOUND IN THE DOCUMENTS. Searched: indemnity.\n\n## Key clauses\nNone.\n\n## Risks and gaps\nNone.\n\n## Not found in the documents\nIndemnity."
    assert all(ok for ok, _ in g(honest, NF, []).values())
    invented = "## Short answer\nYes, clause 9 provides full indemnity for all losses.\n\n## Key clauses\nNone.\n\n## Risks and gaps\nNone.\n\n## Not found in the documents\nNothing."
    r = g(invented, NF, [])
    assert not r["answers_the_question"][0]
    assert not g(honest, NF, [], unverified_quotes=1)["answers_the_question"][0]


def test_doc_pattern_sanity():
    assert re.search(r"not found", "NOT FOUND IN THE DOCUMENTS", re.IGNORECASE)


def test_a_structured_answer_with_an_empty_gap_section_does_not_get_credit_for_the_heading():
    answer = GOOD.replace("Nothing missing.", "")
    assert not g(answer)["says_what_is_not_in_the_documents"][0]

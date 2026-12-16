from app.evals.grade import grade, sentences

SRC = [{"chunk_id": "aaaaaaaa-0000-0000-0000-000000000001", "document": "harbor.pdf"}]
GOOD = "Revenue was 482 million euros, up 12% on 2024 [chunk:aaaaaaaa-0000-0000-0000-000000000001]."


def g(answer, **kw):
    base = {"raw_answer": answer, "sources": SRC, "expect": ["482", "12%"], "doc": "harbor.pdf", "flagged": False, "gave_up": False}
    return grade(**(base | kw))


def test_good_answer_passes_everything():
    assert all(ok for ok, _ in g(GOOD).values())


def test_missing_fact_fails_answers_only():
    r = g("Revenue was 482 million euros [chunk:aaaaaaaa-0000-0000-0000-000000000001].")
    assert not r["answers_the_question"][0] and "12%" in r["answers_the_question"][1]
    assert r["every_claim_cited"][0]


def test_wrong_source_document_fails_answers():
    assert not g(GOOD, doc="other.pdf")["answers_the_question"][0]


def test_uncited_claim_fails_citation_check():
    r = g(GOOD + " The company also employed 3,200 people across the whole group.")
    assert not r["every_claim_cited"][0] and "uncited" in r["every_claim_cited"][1]


def test_short_preamble_is_not_a_claim_and_trailing_tag_attaches():
    r = g("The final answer:\nRevenue was 482 million euros, up 12% on 2024.\n[chunk:aaaaaaaa-0000-0000-0000-000000000001]")
    assert r["every_claim_cited"][0], r


def test_invalid_citation_does_not_count():
    r = g("Revenue was 482 million euros, up 12% on 2024 [chunk:ffffffff-0000-0000-0000-000000000009].")
    assert not r["every_claim_cited"][0]


def test_no_sources_at_all():
    r = g(GOOD, sources=[])
    assert not r["every_claim_cited"][0] and not r["answers_the_question"][0]


def test_flagged_or_gave_up_fails_consistency():
    assert not g(GOOD, flagged=True)["no_contradictions"][0]
    assert not g(GOOD, gave_up=True)["no_contradictions"][0]


def test_sentences_skips_headings():
    assert sentences("# Answer\n\nOne two three. Four five six.") == ["One two three.", "Four five six."]

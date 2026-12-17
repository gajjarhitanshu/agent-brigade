from app.engine.claims import uncited_claims, units

A, B = "aaaaaaaa-1111-2222-3333-444444444444", "bbbbbbbb-1111-2222-3333-444444444444"
V = {A}


def test_label_line_and_its_quote_line_are_one_unit():
    t = f'- **§6.1 Termination, northwind_msa.pdf, page 2**\n  > "Either party may terminate on notice" [chunk:{A}]\n\nNext paragraph here.'
    assert len(units(t)) == 2 and uncited_claims(t, V) == []   # the short trailing line is not a claim


def test_long_statement_without_a_valid_citation_is_flagged():
    t = f"Revenue was 40 million [chunk:{A}].\nThe company also reported strong growth across many different regions."
    assert uncited_claims(t, V) == ["The company also reported strong growth across many different regions."]


def test_a_citation_to_an_unretrieved_chunk_does_not_count():
    assert uncited_claims(f"The supplier must return all customer data within fourteen days of termination [chunk:{B}].", V)


def test_headings_short_lines_and_absences_are_exempt():
    t = ("## Short answer\nNOT FOUND IN THE DOCUMENTS. The indemnity topics searched were indemnity, hold harmless and liability.\n\n"
         "## Not found in the documents\nNothing missing.\n\n- None.\nOK.")
    assert uncited_claims(t, V) == []


def test_every_statement_in_a_cited_unit_is_covered_by_the_unit_citation():
    assert uncited_claims(f"Notice is 60 days. It starts after the first twelve months of the agreement [chunk:{A}].", V) == []


import pytest

from app.engine.claims import assumption_phrases, clean_not_found_tags


def test_the_marker_inside_a_citation_becomes_plain_text():
    assert clean_not_found_tags("- Indemnity [chunk:NOT FOUND IN THE DOCUMENTS] and [ chunk : not found in the documents ].") == \
        "- Indemnity NOT FOUND IN THE DOCUMENTS and NOT FOUND IN THE DOCUMENTS."
    assert clean_not_found_tags(f"cited [chunk:{A}]") == f"cited [chunk:{A}]"          # real citations are untouched


@pytest.mark.parametrize("sentence", [
    "The end of the term is assumed to be the same as the start date.",
    "Which is assumed to be 1 March 2025.", "We assume that the term ends in 2027.", "I assume the notice is 90 days.",
    "Presumably the fee is monthly.", "It is assumed the contract renews.", "This was widely assumed by the parties.",
    "Assuming that the term ends in 2027, notice is due in 2026.", "The assumption that fees stay flat is not stated.",
])
def test_admitted_assumptions_are_detected(sentence):
    assert assumption_phrases(sentence)


@pytest.mark.parametrize("sentence", [
    "The total is EUR 115,200, assuming no increases.",
    'The clause says "all liability is assumed by the Supplier" [chunk:x].',
    "Either party may terminate on 60 days notice.",
    "The Supplier assumes responsibility for the data",
])
def test_legitimate_uses_are_not_flagged(sentence):
    assert assumption_phrases(sentence) == []


@pytest.mark.parametrize("statement", [
    "The question touches on the non-compete period, which is not covered in the provided documents. Nothing is missing.",
    "The agreement does not contain an indemnity clause or any hold harmless provision at all.",
    "There is no mention of a data protection clause anywhere in the services agreement text.",
    "The handbook is silent on non-compete obligations for departing employees after resignation.",
])
def test_statements_of_absence_need_no_citation(statement):
    assert uncited_claims(statement, V) == []


def test_a_positive_claim_still_needs_its_citation():
    assert uncited_claims("The agreement contains a broad indemnity clause covering all losses of the Customer.", V)

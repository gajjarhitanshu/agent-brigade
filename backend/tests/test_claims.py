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

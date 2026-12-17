import pytest

from app.engine.quotes import (
    describe,
    extract_quotes,
    mark_unverified,
    normalize,
    verify_quotes,
)

CID = "aaaaaaaa-1111-2222-3333-444444444444"
CHUNK = ("12.1 Either party may terminate this Agreement for convenience on 60 days' written notice to the other party. "
         "12.2 Termination does not affect accrued rights.")


def v(answer, chunks=None):
    return verify_quotes(answer, chunks or {CID: CHUNK})


# ---------- accepted ----------
@pytest.mark.parametrize("answer", [
    f'"Either party may terminate this Agreement for convenience on 60 days\' written notice" [chunk:{CID}]',
    f'“Either party may terminate this Agreement for convenience on 60 days’ written notice” [chunk:{CID}]',     # curly quotes + apostrophe
    f'> "either PARTY may terminate this agreement for convenience" [chunk:{CID}]',                              # blockquote, different case
    f'"Either party may terminate this Agreement for convenience on 60 days\' written notice" (§12.1, page 7) [chunk:{CID}]',
    f'"Either party may terminate this Agreement for convenience on 60 days\' written notice". [chunk:{CID}]',
    f'"Either   party may terminate this\nAgreement for convenience" [chunk:{CID}]',                              # whitespace and line breaks
    f'"**Either party** may terminate this Agreement" [chunk:{CID}]',                                           # markdown emphasis
    f'"Either party may terminate ... on 60 days\' written notice to the other party" [chunk:{CID}]',            # omission marked with ...
    f'"Either party may terminate [...] to the other party" [chunk:{CID}]',
    f'"Either party may terminate… accrued rights" [chunk:{CID}]',                                              # unicode ellipsis, text in order
    f'He said "Services" [chunk:{CID}] and nothing else.',                                                      # defined term, too short to be a quotation
    "No quotation marks in this answer at all [chunk:" + CID + "].",
])
def test_faithful_quotes_pass(answer):
    assert v(answer) == [], v(answer)


# ---------- rejected ----------
@pytest.mark.parametrize("answer,reason", [
    (f'"Either party may terminate this Agreement for convenience on 30 days\' written notice" [chunk:{CID}]', "not_in_chunk"),   # one changed number
    (f'"Either party must terminate this Agreement for convenience" [chunk:{CID}]', "not_in_chunk"),                                # may -> must
    (f'"Each party may terminate this Agreement for convenience" [chunk:{CID}]', "not_in_chunk"),
    (f'"Termination does not affect accrued rights ... Either party may terminate" [chunk:{CID}]', "not_in_chunk"),                # fragments out of order
    (f'"The Supplier shall indemnify the Customer against all losses" [chunk:{CID}]', "not_in_chunk"),                              # invented clause
    (f'"Either party may terminate this Agreement for convenience" [chunk:{CID.replace("a", "b")}]', "unknown_chunk"),
    ('"Either party may terminate this Agreement for convenience on 60 days written notice"', "uncited"),                         # long quote, no tag
])
def test_altered_invented_or_uncited_quotes_are_caught(answer, reason):
    got = v(answer)
    assert [p.reason for p in got] == [reason]


def test_each_quote_is_checked_against_its_own_chunk():
    other = "bbbbbbbb-1111-2222-3333-444444444444"
    chunks = {CID: CHUNK, other: "13.1 This Agreement is governed by the laws of England and Wales."}
    ok = f'"governed by the laws of England and Wales" [chunk:{other}]'
    wrong_chunk = f'"governed by the laws of England and Wales" [chunk:{CID}]'      # real text, wrong source
    assert v(ok, chunks) == [] and [p.reason for p in v(wrong_chunk, chunks)] == ["not_in_chunk"]


def test_several_quotes_report_every_failure():
    ans = f'"Either party may terminate this Agreement" [chunk:{CID}] and "Either party may NOT terminate" [chunk:{CID}] and "invented text here, long" [chunk:{CID}]'
    assert len(v(ans)) == 2


def test_an_ellipsis_cannot_hide_an_arbitrary_claim():
    assert v(f'"Either party may terminate ... and pay a penalty of one million euros" [chunk:{CID}]')


# ---------- helpers ----------
def test_normalize_is_forgiving_about_typography_only():
    assert normalize("Party’s  “X” — Y") == normalize("party's \"x\" - y")
    assert normalize("60 days") != normalize("30 days")


def test_extract_reads_the_tag_after_the_quote():
    q = extract_quotes(f'See "Either party may terminate" (§12.1) [chunk:{CID.upper()}] below.')
    assert len(q) == 1 and q[0].chunk_id == CID


def test_mark_unverified_replaces_only_the_failing_quote():
    ans = f'Good: "Either party may terminate this Agreement" [chunk:{CID}]. Bad: "Either party must pay a fee of ten euros" [chunk:{CID}].'
    out = mark_unverified(ans, v(ans))
    assert '"Either party may terminate this Agreement" [chunk:' in out and "UNVERIFIED QUOTE" in out
    assert '"Either party must pay a fee of ten euros"' not in out and "Either party must pay a fee of ten euros" in out


def test_describe_tells_the_writer_what_the_clause_really_says():
    ans = f'"Either party may terminate on 30 days notice" [chunk:{CID}]'
    text = describe(v(ans), {CID: CHUNK})
    assert "not in that chunk" in text and "60 days' written notice" in text and "WITHOUT quotation marks" in text
    assert "do not invent one: write NOT FOUND IN THE DOCUMENTS" in text

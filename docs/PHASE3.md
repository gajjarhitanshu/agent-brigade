# Phase 3 — Policy & contract Q&A (detailed plan)

Status: **built (2026-12-17), awaiting your "Phase 3 done".** Results and deviations are in section 9. The answers to section 8 were: add DOCX (yes), scans unsupported, synthetic corpus only, Langfuse off for good, disclaimer as worded.

## 1. Decisions already made (2026-12-17)

| Area | Decision |
| --- | --- |
| First real use case | Policy and contract Q&A (contracts, policies, handbooks) |
| Export | Markdown file + PDF |
| Auth | Single owner only: one login, everything is yours |
| Data privacy | **Everything stays local.** No Gemini calls, no external services |

Consequences of "everything stays local" (these change fixed decisions in DEVELOP.md section 1):

- **Manager becomes local `qwen3:8b`** (config change in `config/models.yaml`, no fallback). Gemini keys become optional.
  The 20-requests-a-day Gemini cap stops mattering. Phase 1's all-local eval scored 5/5, but on easy single-fact
  questions; contracts are harder (see risks).
- **Langfuse Cloud tracing must stay off.** It would send prompts and answers, which contain document text, to a third
  party. Tracing will refuse to start unless `ALLOW_CLOUD_TRACING=1` is set explicitly.
- Everything else already runs locally: Postgres, Redis, Ollama, `nomic-embed-text`.

This is not legal advice, and the product must say so (section 4D).

## 2. What gets built

### A. Local-only mode and guard rails
- `config/models.yaml`: manager `model: ${LOCAL_CHAT_MODEL}`, no fallback. `check_setup.sh` stops requiring Gemini.
- Tracing guard (above). `.env.example` updated.
- **Proof that nothing leaves the machine:** run a full contract order with the worker started behind a dead proxy
  (`HTTPS_PROXY=http://127.0.0.1:9`, `NO_PROXY=localhost,127.0.0.1`). Any external call fails loudly; the order must still be served.
  Plus a unit test that every configured model id is an `ollama` model.

### B. Single-owner auth
- Owner password set once with `uv run python -m app.auth set-password` (prompted, never echoed, never printed). Stored as a
  salted **scrypt** hash (Python standard library, no new dependency) in `.env`. A random `SESSION_SECRET` is generated.
- `POST /auth/login` sets an `HttpOnly`, `SameSite=Lax` signed session cookie; `POST /auth/logout`; `GET /auth/me`.
- Every route except `/health` and `/auth/*` requires the session, **including the SSE stream, approve and exports**.
- State-changing requests also need a custom header (CSRF defence). 5 failed logins lock out for 1 minute (Redis).
- API binds to `127.0.0.1` only. Web: `/login` page, redirect on 401, logout button.
- Not in scope: multiple users, password reset by email. (Phase 4 adds users; no `owner_id` columns yet.)

### C. Better document handling for contracts
- **Clause-aware chunking for PDFs.** Today PDF chunks have a page but no heading. Detect numbered clauses
  (`12.`, `12.3`, `ARTICLE IV`, `Section 5`) so citations read "§12.3 Termination, page 7".
- **`date_calc` tool** (deterministic): add days/months to a date, difference between dates, "60 days after notice".
  Local 8B models are unreliable at date arithmetic, and notice periods and renewal dates are central to contracts.
  `calculator` already exists for amounts.
- DOCX ingestion and OCR are open questions (section 8).

### D. The `contract_qa` pack and a new engine safeguard
Pack roles (max 5 waiters): `clause_finder` (kb_search: exact clauses, quotes with chunk ids), `analyst` (kb_search,
calculator, date_calc: obligations, deadlines, amounts, conditions, exceptions), `risk_checker` (kb_search: checks for
standard clauses such as liability cap, termination, renewal, indemnity, governing law, confidentiality, and says "not
found" when absent), `writer`, `checker`.

Review checklist: `answers_the_question`, `every_claim_cited`, `quotes_are_verbatim`, `says_what_is_not_in_the_documents`,
`risks_and_gaps_flagged`.

**New engine feature, `verify_quotes: true` (pack flag):** the writer must quote clauses as `"…" [chunk:<id>]`. Before the
manager reviews, code checks that each quoted text really appears in that chunk (whitespace, case and quote marks
normalised). A mismatch is rejected deterministically with the failing quotes listed, exactly like invalid citations
today. A misquoted clause is the worst failure in this domain, so this is a code gate, not a model judgement.

Output template `contract_answer.md`: Short answer, Key clauses (verbatim quotes with section and page), Risks and gaps,
Not found in the documents, Sources, and a fixed disclaimer: "This is an automated summary, not legal advice."

### E. Export
- `GET /runs/{id}/export.md` and `GET /runs/{id}/export.pdf`, both as attachments, only for served runs (409 otherwise),
  both behind auth. Contents: question, date, answer, a sources table (document, section, page, chunk id), review
  summary (passed or flagged, retries), the bill, the disclaimer.
- PDF is built locally with PyMuPDF's HTML-to-PDF (`pymupdf.Story`), **verified to work with no new dependency**, including curly quotes.
- Web: "Download Markdown" and "Download PDF" buttons on the result. The answer is rendered as Markdown (blockquotes for
  clauses) via `react-markdown` (free, small).

### F. Scene
Unchanged, except: `date_calc` gets a Calendar station label and the pack's example questions appear on the order form.

## 3. Test and evaluation plan

- **Synthetic contract corpus** (invented, generated locally, nothing downloaded): a services agreement, an NDA and an
  employment policy, with known facts (notice period, liability cap, auto-renewal, governing law) and **deliberately
  missing clauses** (no indemnity, no non-compete).
- **8 eval questions:** 4 single-clause lookups, 1 date calculation, 1 multi-document comparison, 2 unanswerable
  ("not found" is the correct answer).
- Graded deterministically: expected facts present, valid citations, **every quote verified verbatim**, unanswerable
  questions answered "not in the documents" without invention, and the review passing without being flagged.
  Run: `uv run python -m app.evals --pack contract_qa`, all-local.
- Unit tests for: quote verifier, `date_calc`, clause detection, auth (401s, cookie flags, lockout, SSE and approve
  protected), export contents (PDF reopened and text checked), tracing guard, "all models are ollama".

## 4. Build order (each step: code, tests, commit, PROGRESS.md)

1. Local-only config, tracing guard, setup-script change, dead-proxy proof.
2. Single-owner auth (backend), then the login page.
3. Clause-aware PDF chunking.
4. `date_calc` tool.
5. `verify_quotes` engine feature.
6. `contract_qa` pack, template, synthetic corpus.
7. Export (Markdown, PDF), buttons, Markdown rendering.
8. Contract eval; iterate prompts until results are honest and stable. Then PROGRESS.md and README.

## 5. Done when

- [ ] All backend and web tests pass; lint and typecheck clean.
- [ ] Nothing is reachable without logging in (verified in the browser, including the SSE stream).
- [ ] A contract order completes end to end on local models only, **with the dead-proxy setup**, with approval.
- [ ] A misquoted clause is caught and rejected (test), and the contract eval shows **no unverified quote in any unflagged answer**.
- [ ] Contract eval reports per-item results on the 8 questions. Targets, not promises: at least 6 of 8 correct, and both
      unanswerable questions handled correctly. The real numbers go in PROGRESS.md whatever they are.
- [ ] Markdown and PDF downloads open and contain the answer, sources, bill and disclaimer.
- [ ] You say "Phase 3 done".

## 6. Risks (honest)

- **Local 8B manager and legal text.** Planning and reviewing dense legal language is harder than the Phase 1 demo.
  Expect slower orders (minutes) and some bad plans or reviews. The code gates (citation check, quote check) protect
  against fabricated quotes, but **cannot** protect against a wrong interpretation. Reviewers must read the sources.
- **Retrieval quality on real contracts is unproven**; Phase 1 only tested tiny synthetic PDFs. Long definitions sections
  and cross-references ("subject to clause 9") may be missed.
- **Scanned contracts** (images) are rejected today. Many real contracts are scans.
- 16 GB RAM: no models larger than 8B.

## 7. Out of scope for Phase 3

Multi-user, per-user limits, Hindi, fine-tuning (Phase 4). Any paid service. Cloud tracing. Legal conclusions.

## 8. Open questions for you

1. **DOCX ingestion** (contracts are usually Word): add `python-docx` (free)? Recommended: yes.
2. **Scanned PDFs / OCR:** needs installing Tesseract with Homebrew (system software, so I'd ask first). Do it now, or leave scans unsupported?
3. **Your own contracts:** I will only use the synthetic corpus for tests and evals. If you later try real ones, they stay on this machine. Anything else you want covered, such as a contract type?
4. **Tracing:** keep Langfuse off for good (recommended), or later self-host it locally?
5. **Disclaimer:** always append "not legal advice" to answers and exports. Okay as worded?


## 9. What was built, and what actually happened

Built as planned, plus things the real runs forced (see PROGRESS.md for the full story):
local-only config and the dead-proxy proof; single-owner auth; clause-aware chunking with DOCX; `date_calc`; `verify_quotes`;
the `contract_qa` pack; Markdown and PDF export; the contract eval. Additions that were not in the plan, each found by running the real models:
`cite_every_claim` (code rejects uncited statements), `ground_tool_inputs` (date and amount inputs must come from the documents),
`no_assumptions` (answers that admit a guess are rejected), `allow_not_found`, a retry for transient model errors, a budget wrap-up
step, and "token budgets belong to the pack, never the manager" (a local manager planned 2,000 tokens for a task that needs 40,000).

### Contract eval (8 questions, local models, every run is a real run)

| Run | Completed | answers | cited | quotes verbatim | gaps stated | structure | review passed |
|---|---|---|---|---|---|---|---|
| 1 (first, before fixes) | 6/8 | 6/6 | 5/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| 2 | 7/8 | 6/7 | 7/7 | 6/7 | 7/7 | 7/7 | 6/7 |
| 4 | 8/8 | 7/8 | 8/8 | 8/8 | 8/8 | 8/8 | 5/8 |
| **5 (last full run)** | **8/8** | **7/8** | **8/8** | **8/8** | **8/8** | **8/8** | **7/8** |
| 6 (Q6, Q7 only, after the last fix) | 2/2 | 1/2 | 2/2 | 1/2 | 2/2 | 2/2 | 1/2 |

(Run 3 stopped at Q6 on a bug in the eval harness itself, so it is not a result.)

- **Target met:** at least 6 of 8 correct (7/8 on the last full run). **No unverified quotation was ever served unflagged**, checked by the
  engine and again independently against the database.
- **Target not reliably met:** "both unanswerable questions handled correctly". Q7 passes after the last fix. **Q6 is flaky**: the
  writer sometimes invents quotations for an indemnity clause that does not exist. The quote checker catches them every time and the
  answer is served *flagged* with the invented quotes marked UNVERIFIED, but it is not a clean pass (passed in run 5, flagged in run 6).
- **Q3 (a date that needs two clauses and a calculation) is still a miss.** Early runs gave a confidently wrong date (calculated from an
  "assumed" start date). Now the invented input is refused and the answer says the date is not specified, which is honest but still wrong,
  because §2.1 makes it derivable. Code can refuse invented inputs; it cannot make an 8B model reason across clauses.
- Timing: about 2 to 6 minutes and 15,000 to 60,000 tokens per question on this Mac. Nothing leaves the machine.

### What this means for use
Treat answers as a fast, cited first read, never as the final word. Open the cited clauses. A flagged answer is a signal to read the
source yourself. The system can still misunderstand a clause that it quotes correctly.

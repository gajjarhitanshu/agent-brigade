# PROGRESS

## 2026-12-17 — Phase 0 (Mac setup)
Done:
- Installed gh 2.107.0 and node@22 (v22.24.0, linked). uv, pnpm, Docker, Ollama already present.
- `scripts/check_setup.sh`: 16 passed, 0 failed.
- Live checks: Gemini `gemini/gemini-3.5-flash` OK (free tier; `gemini-3.8-flash` errored, `gemini-2.5-flash` no longer available to new users).
  Local `ollama_chat/qwen3:8b` OK. Embeddings `nomic-embed-text` OK (768 dims).
- **Local tool calling: WORKS** — qwen3:8b returned a valid `add(a=2, b=3)` call. Waiters can use native tool calls.
- Note: LiteLLM tries to fetch a model-cost map from GitHub; set `LITELLM_LOCAL_MODEL_COST_MAP=True` to avoid slow timeouts.

Next: user says "Phase 0 done, start Phase 1".
Open problems: none.

## 2026-12-17 — Phase 1, step 1
Done: docker-compose (pgvector pg16 + redis 7, both healthy), `backend/` uv project with deps, FastAPI `/health`, Alembic initial migration (runs, events, documents, chunks; pgvector ext; generated tsvector column), health test passing.
Next: step 2 — event schema, store, Redis publisher, SSE endpoint + tests.

## 2026-12-17 — Phase 1, step 2
Done: event schema (14 types, terminal = order.served/run.failed), `EventBus` (Postgres store with per-run row lock for strictly increasing seq, Redis publish after commit), replay-then-live stream with dedupe and gap fill, `GET /runs/{id}/events?after=` SSE route. 7 tests pass (separate `agents_test` DB, fakeredis).
Next: step 3 — LLM adapter (role→model, fallback, token counting) with fake LLM tests.

## 2026-12-17 — Phase 1, step 3
Done: `config/models.yaml` + env-expanding loader; `LLM` adapter (role→model, manager Gemini→qwen3 fallback on any provider error, `<think>` stripping, tool-call parsing, per-agent `Ledger`, agent token budget + run cap enforcement via `BudgetExceeded`, usage estimate when provider omits it, embeddings). Backend is injectable; 11 new fake-LLM tests, 18 total pass.
Note: waiter role has no fallback (a failing local model fails the task). Cost is 0 unless `price_per_1m_tokens` is set per role.
Next: step 4 — pack schema, loader, validator, demo pack + tests.

## 2026-12-17 — Phase 1, step 4
Done: pack pydantic schema, loader/validator (`PackError` with readable messages: unknown tool, unknown model role, max_waiters over hard cap, duplicate role ids, empty checklist, missing template, bad YAML), `packs/demo_research.yaml` exactly as in DEVELOP.md, `packs/templates/answer.md`. 11 new tests, 29 total pass.
Note: known tools are a static set (`BUILTIN_TOOLS`) until the registry exists in step 5; switch the validator to the registry then.
Next: step 5 — tool registry + pdf_parse, calculator.

## 2026-12-17 — Phase 1, step 5
Done: `ToolRegistry` (pydantic arg validation, per-role allowlist, errors returned as `{"error": ...}` not raised, LLM tool specs); `calculator` (AST-walk evaluator, no eval; blocks huge exponents, names, attribute access); `pdf_parse` (PyMuPDF, page markers, page range, 30k-char cap, confined to the uploads dir). Pack validator now uses `ALL_TOOL_NAMES` from the registry. 27 new tests, 56 total pass.
Note: `web_fetch` is intentionally not implemented or accepted by packs yet (off by default per plan). `kb_search` is a known name but registers in step 6.
Next: step 6 — knowledge ingestion + hybrid `kb_search`.

## 2026-12-17 — Phase 1, step 6
Done: parsing (PDF per page; TXT/MD split by headings), paragraph chunking (~650 tok target, 800 max, 80 overlap, metadata kept), `KnowledgeBase.ingest` (sha256 cache: same bytes never re-parsed/re-embedded; file saved as `uploads/<hash>.<ext>` for pdf_parse), hybrid `search` (tsvector OR-query + pgvector cosine, 30 candidates each, RRF k=60, top 8, optional document scope), `kb_search` tool, `POST/GET /documents` (25 MB cap, 422 on unsupported/empty/scanned). nomic task prefixes (`search_document:` / `search_query:`) applied. Registry now == `ALL_TOOL_NAMES`. 18 new tests, 74 total pass.
Real-model smoke test: embeddings are 768-dim, 2 of 3 toy queries ranked the right section first (third had it in top 2). Judge retrieval properly in the step 11 eval.
Known limits: scanned/image PDFs are rejected (no OCR); PDFs have no heading metadata.
Next: step 7 — LangGraph flow (manager plan/review, waiters) + Arq worker.

## 2026-12-17 — Phase 1, step 7
Done: LangGraph flow `intake → plan → hire → dispatch ⇄ waiter (parallel via Send) → review → assemble → serve`.
- Manager (`engine/manager.py`): JSON plan/review with one repair retry then readable `ManagerError`; plan validation (known roles, unique ids, deps exist, no cycles, role cap = min(pack.max_waiters, hard cap 7), budgets clamped to the role's, `final_task` defaulting to last sink).
- Waiters (`engine/waiter.py`): generic tool loop (max 6 steps), per-task-attempt token budget, emits task.started / tool.called / knowledge.retrieved / task.completed.
- Review: deterministic check first (cited `[chunk:<uuid>]` ids must have been retrieved), then manager review vs pack checklist. Reject → only affected tasks + their dependents are redone with feedback; max 2 retries, then served with `flagged: true`.
- Serve: bill per agent (tokens, duration, cost), sources = cited retrieved chunks; result persisted before `order.served`.
- Runner never raises: any failure → `run.failed` with readable message. Arq worker (`app.worker.WorkerSettings`), `POST /runs`, `GET /runs/{id}`, `GET /packs`.
- 15 engine tests with a scripted fake LLM (parallelism, rejection+retry, bad citation, exhausted retries, plan repair/failure, Gemini→local fallback). Mutation-checked the parallel test. 89 total pass.
NOT yet verified against real models or a live worker/API process: do that after step 8.
Next: step 8 — approval interrupt + `POST /runs/{id}/approve`.

## 2026-12-17 — Phase 1 COMPLETE (steps 8–11 + live verification)
Built: approval pause (LangGraph interrupt, Postgres checkpointer, `POST /runs/{id}/approve`, atomic claim so double-clicks 409, approval wait excluded from the bill); optional Langfuse tracing (skips cleanly without keys; **not verified with real keys**, none set); Next.js order form + live text timeline (`web/`); eval script `uv run python -m app.evals`; README.

### Done-when checklist (Phase 1)
- [x] `docker compose up -d` + `uv run fastapi dev` + `uv run arq app.worker.WorkerSettings` + `pnpm dev` all started and used together.
- [x] Demo order with 2 PDFs (harbor + nimbus) end-to-end with approval, cited answer and bill (real models; via API script, and via the browser with 1 PDF).
- [x] Parallel tasks: real run cb438fb9… — t1 and t2 `task.started` 16 ms apart, overlapping ~2 min. Also a mutation-checked unit test.
- [x] Forced bad answer → `review.rejected` → retry → `review.passed` on real models (`ENGINE_DEBUG_FORCE_BAD_ANSWER=1`, run 39e3943a…). Also covered by tests (bad/numeric/missing citations, manager rejection, exhausted retries → flagged).
- [x] Reload mid-run restores the full timeline — checked in the browser during planning and again at the approval pause (SSE replay).
- [x] Manager falls back to local model when Gemini errors — checked with an invalid key against real services, and it happened for real when the free quota ran out.
- [x] 113 backend tests pass (fake LLM, throwaway DB); web lint + typecheck clean; eval script runs. Final eval, all-local manager: answers_the_question 5/5, every_claim_cited 5/5, no_contradictions 5/5.
- [ ] User approves moving to Phase 2.

### Things learned from real runs (not visible to fake-LLM tests)
- **Gemini free tier = 20 requests/day per model** (429 RESOURCE_EXHAUSTED). Each order uses ≥2 manager calls (plan + review, more on retries), so ~8 orders/day. When exhausted the manager silently ran on qwen3:8b; events now record `fallback_reason`. Decision needed from user: accept, or add another free Gemini model (separate quota) to the fallback chain.
- Gemini latency is erratic (4–100 s for tiny calls); `gemini-3.7-flash` took 187 s; `gemini-3.8-flash` errored; `gemini-2.5-flash` no longer offered to new users.
- qwen3:8b thinking is slow and breaks Ollama JSON mode: `think: false` (models.yaml) fixed both (556 s → ~90 s per order, review `{}` → valid).
- Local models fabricate citations (`[chunk:2]`, file names, copied prompt examples). Defences: strict `[chunk:<id>]` validation against retrieved ids, valid ids listed to waiters and in rejections, no example ids in prompts (tested), one nudge when a waiter skips its tools, `require_citations` pack flag (additive to the DEVELOP.md pack format).
- Timings now (local manager): 54–165 s per order. Retrieval is only evaluated on 3 tiny synthetic PDFs, so quality on real documents is unproven.

### Known limits / deviations
- No reject-with-comment path, only approve. Scanned PDFs rejected (no OCR). `web_fetch` not implemented. Generic mode (no pack) not built (marked lower priority in DEVELOP.md).
- Order form lives on `/`, timeline on `/runs/[id]` (DEVELOP.md described one page).
- Browser file picker sets one file at a time in my test tooling; the form supports multiple.

## 2026-12-17 — Phase 2 COMPLETE (restaurant scene)
Decisions: user chose community Rive files, then (after I browsed the marketplace: only one-off clips in mixed styles, no manager/waiter set with our 8 states, the closest — "Chef tossing dough", CC BY — is built from AI-generated raster parts; nothing downloaded) chose **draw in code, Rive later**. Characters are flat-vector PixiJS behind a `Character`/`CharacterFactory` interface so Rive files can replace them without touching choreography/playback.

Built (`web/src/scene`, `web/src/components`): pure world reducer, event→beats choreography, XState playback (strict seq order, 2–4x catch-up, skip-to-now, replay, reduced motion), PixiJS scene (5 zones: manager's desk + menu board, kitchen stations, pantry shelf, the pass with plates + lamp, dining room with table/customer/bill), clickable characters with a side panel (role, tools, live log), controls bar, Phase 1 text timeline kept beside the scene. `@pixi/react` v9 (`<Application onInit>`) hosts the canvas; the scene itself is imperative.

### Done-when (Phase 2)
- [x] A stored run replays exactly. 58 vitest tests on three REAL event logs (reject+retry, parallel, clean): animated playback, live one-at-a-time arrival, skip-to-now at any point, and double replay all end in the identical world; nothing applied twice (mutation-checked: a fake that ignores cancel makes it fail). In the real browser the final actor states/positions were identical after natural playback, after Replay, after Replay+Skip, and in reduced motion (replays in ~54 ms).
- [x] A live run animates in sync with the backend: placed a real order, watched the page (events received = events applied, backlog 0 while idle; bounded lag of ~2 events during long walks), approved in the UI, served; a stored replay of that same run ended in the same scene as the live one.
- Production `pnpm build`, lint, typecheck clean. Backend untouched (113 tests).

### Found along the way
- Pixi v8 `Graphics.arc()` continues from the previous point and drew a stray streak across the scene; replaced with polygon domes / quadratic curves. Visible only in the real browser.
- React 19 lint forbids ref writes during render and sync setState in effects; reduced-motion uses `useSyncExternalStore`.
- Next.js here needs `useParams()` under `<Suspense>`.
- The live run's manager was the local model (Gemini free quota already used up that day).

### Known limits
- One table per run (no multi-order floor). The approve button can appear a few seconds before the scene finishes animating up to that point (the queue catches up).
- Layout checked in the ~800–1300 px browser pane only; not tuned for phones. Tiny text in the canvas at small widths.
- No sound. Eight states are procedural poses, not hand-animated.
- Phase 3 not started: first real use-case pack, export, simple auth.

## 2026-12-17 — Phase 3 planned (not started)
User approved Phase 2 and chose for Phase 3: policy & contract Q&A, export as Markdown + PDF, single-owner auth, **everything local** (manager moves to local qwen3:8b; Langfuse Cloud must stay off). Detailed plan and five open questions: `docs/PHASE3.md`. Verified before planning: PyMuPDF `Story` makes PDFs with no new dependency; stdlib scrypt works for the owner password.
Note: `DEVELOP.md` is referenced by README/PROGRESS but was never added to the repo (it only existed as pasted text); the user may want to add it.

## 2026-12-17 — Phase 3, step 1: local-only mode
Done: `config/models.yaml` manager is local `qwen3:8b` with no fallback (no hosted model anywhere); Gemini vars optional (`check_setup.sh` 15/15 without requiring them); Langfuse Cloud now needs `ALLOW_CLOUD_TRACING=1` on top of keys (keys alone leave it OFF with a warning); fallback mechanism stays tested via `tests/models_fallback.yaml` (test-only hosted→local config). `scripts/verify_local_only.py`: runs a real order and samples every connection of the API and worker with lsof.
**Proof:** API + worker started behind a dead proxy (`HTTPS_PROXY=http://127.0.0.1:9`), real order served end to end (plan, 3 waiters, review, approval); 125 samples saw only `127.0.0.1:11434` (Ollama), `[::1]:5432` (Postgres), `[::1]:6379` (Redis). Plan and review were produced by the local model. Limit: this watches our two processes, not Ollama's own behaviour, and a sampled check can miss a very short connection; it is strong evidence, not a mathematical proof.
Tests: 118 backend pass.
Next: step 2 — single-owner auth.

## 2026-12-17 — Phase 3, step 2: single-owner auth
Done: `app/auth.py` (scrypt password hash, HMAC-signed 7-day session cookie, `require_owner` dependency, CSRF header check, `.env` writer, `python -m app.auth set-password` CLI), `/auth/login|logout|me`, lockout (5 failures -> 60 s, Redis), every router except `/health` + `/auth/*` protected (including the SSE stream, approve, documents), API docs/schema not published, web `/login` page + `AuthGate` + logout + credentialed fetch/EventSource + redirect on an expired session, safe `next` redirect (same-site paths only).
Hardening found while planning: `docker-compose.yml` published Postgres (password `agents`) and Redis (no password) on ALL interfaces; now `127.0.0.1` only (containers recreated, data intact), Next.js dev/start bound to `127.0.0.1`, uploads folder created `0700`.
Verified: 20 auth tests; a black-box sweep calls every discovered route unauthenticated and needs 401. **Mutation check caught my first version of that test passing vacuously** (FastAPI wraps included routers in `_IncludedRouter`, so it only ever saw `/health`) — replaced and re-mutated. Browser: logged-out redirect keeps the destination, wrong password message, login returns to the requested page, session cookie invisible to page scripts, logout -> `/login` and 401 on `/auth/me` and on the SSE stream. Real Redis: 5 wrong passwords then the right one -> 429 `Retry-After: 60`; missing CSRF header -> 403.
Tested with a THROWAWAY password set only in the API process environment; your `.env` has no `OWNER_PASSWORD_HASH` yet, so **you must run `uv run python -m app.auth set-password` before you can log in**.
Tests: 138 backend, 58 web.
Next: step 3 — clause-aware chunking + DOCX ingestion.

## 2026-12-17 — Phase 3, step 3: clause-aware chunking + DOCX
Done: `knowledge/clauses.py` segments PDF text blocks / DOCX paragraphs / TXT paragraphs into clause segments labelled `§12.3 Termination`, `Article IV Fees…` (numbered headings, numbered clause paragraphs inheriting the parent title, ARTICLE/SECTION, DOCX Heading styles; sub-items `(a)` stay inside their clause; a clause continuing on the next page becomes a new segment with the true page; ordinary sentences starting with a number are NOT clauses). PDF parsing now uses PyMuPDF blocks (reading order). DOCX ingestion via `python-docx` (paragraphs + tables in order). Embeddings now get `heading\ntext` (context for short clauses); the STORED chunk text stays verbatim (needed by the quote verifier).
Limits (honest): Word's automatic list numbers are not in the file text, so auto-numbered DOCX clauses are cited by heading text, not number; DOCX has no pages; heading detection is heuristic (tested on synthetic contracts only); scans still unsupported.
Tests: 154 backend (16 new), web lint/tsc clean. Web upload accepts `.docx`.
Next: step 4 — `date_calc` tool.

## 2026-12-17 — Phase 3, step 4: `date_calc` tool
Done: exact date arithmetic the model must not do itself: add/subtract days, weeks, months, years (month-end clamping, leap years), business days (Mon–Fri; public holidays NOT considered and the result says so), signed day difference, weekday. Only unambiguous input formats; `03/07/2025` is refused with an actionable message (a wrong day/month guess would silently shift a legal deadline). Registered, allowed in packs, and gets a "Calendar" station in the scene.
Tests: 39 new (backend 193 total), web 59.
Next: step 5 — `verify_quotes` engine feature.

## 2026-12-17 — Phase 3, step 5: `verify_quotes`
Done: pack flag `verify_quotes`. `engine/quotes.py` extracts `"…" [chunk:<id>]` quotations (straight/curly quotes, blockquotes, optional "(§12.1, page 7)" before the tag) and checks each appears word for word in THAT chunk (forgiving only about case, quote marks, dashes, whitespace, markdown emphasis; `...`/`…` allowed for omissions but fragments must appear in order; changed numbers or `may`->`must` fail; real text from the wrong chunk fails; a long quotation with no tag fails; defined terms under 12 chars are not quotations). Review runs it as a deterministic check before the manager model (reason includes what the chunk really says); waiters get the exact clause texts in their prompt so they can copy; and `assemble` re-verifies as a safety net: a quote that is still wrong after the retries is served FLAGGED and rewritten as `⚠ [UNVERIFIED QUOTE, NOT FOUND IN THE CITED CLAUSE: …]` (result carries `unverified_quotes`), so nobody can mistake it for a real quotation.
Mutation-checked three ways (verifier always-true: 12 tests fail; review hook disabled: 2 fail; assemble safety net removed: 1 fails).
Tests: 224 backend. Limits: checks wording, not meaning (a faithful quote can still be misread); a model can sidestep by paraphrasing without quotation marks (the prompt and reviewer handle that, code cannot).
Next: step 6 — `contract_qa` pack, template, synthetic contract corpus.

## 2026-12-17 — Phase 3, step 6: `contract_qa` pack, corpus, grader
Done: `packs/contract_qa.yaml` (clause_finder, analyst [kb_search + calculator + date_calc], risk_checker, writer, checker; `require_citations`, `verify_quotes`, new `allow_not_found`), `contract_answer.md` template ending "This is an automated summary, not legal advice.", `allow_not_found` (an answer saying NOT FOUND IN THE DOCUMENTS needs no citation — nothing exists to cite; without the flag it is still rejected), served `sources` are lean (no clause text) and show the clause label. Synthetic corpus (`app/evals/contract_corpus.py`): flowing multi-page PDFs (services agreement, NDA, employee handbook) with deliberately missing clauses (no indemnity, no data protection, no non-compete); 8 questions (5 lookups incl. a calculator question and a date question, 1 two-document comparison, 2 unanswerable). `grade_contract` + `python -m app.evals --pack contract_qa`: expected facts (with alternatives), valid citations per claim unit, quotes verified TWICE (engine + independent re-check against the chunk text in the DB), "not found" behaviour, answer structure, review not flagged.
Real flowing PDFs exposed three clause-detector bugs my hand-made PDFs hid (PDF ligatures `ﬁ`; heading glued to its first clause in one text block; `1.1 "Services" means…` not recognised as a clause) — all fixed with regression tests. My grader also once gave credit for a section HEADING saying "Not found in the documents" — fixed (body text only).
Tests: 250 backend.
Next: quick real-model trial, then step 7 (export).

## 2026-12-17 — Phase 3, step 7: export (Markdown + PDF) and answer display
Done: `app/export.py` (pure functions of run + pack + events): Markdown with header (question, date, run id, status, models — "all on this computer" only when every model is Ollama), the answer with `[chunk:id]` -> `[n]` numbers matching a sources table (document, clause, page, chunk id), review history, bill, and the pack `disclaimer` at top and end. PDF via PyMuPDF Story (no new heavy dependency; `markdown` added for conversion): A4, tables, blockquotes, red UNVERIFIED markers, footer with disclaimer + "page i of n". Model output is untrusted: `<` is escaped before rendering (tested with `<img src=file://…>`/`<script>`/links; none become tags or links). `GET /runs/{id}/export.md|pdf`: attachment, `no-store`, 409 unless served, behind login. `disclaimer` is now a pack field used by the template and exports (contract_qa: "This is an automated summary, not legal advice."). The UNVERIFIED marker is plain text (no emoji glyph that PDF fonts lack).
Web: answer rendered as Markdown (react-markdown, which never renders raw HTML), numbered citations, numbered sources list with clause/page, disclaimer, download buttons, red banner when quotes are unverified.
Checked in a browser with a real served contract run: Markdown renders, sources show `northwind_msa.pdf, §6.1 Termination, page 2`, both downloads return 200 with correct types with the session and 401 without. Looked at a rendered PDF page.
Tests: 263 backend, 64 web.
Next: step 8 — full contract eval on local models.

## 2026-12-17 — Phase 3, steps 8–9: contract eval on real models, fixes, final proof  (PHASE 3 BUILT)
Five full eval runs plus a targeted re-run; table and honest reading in `docs/PHASE3.md` section 9. Headline: 7/8 correct on the last full run, 8/8 completed, **no unverified quotation ever served unflagged**; Q6 (an absent indemnity clause) is flaky (invented quotes are caught and the answer is flagged, not clean); Q3 (date needing two clauses + a calculation) is still a miss, now an honest "not specified" instead of a wrong date.

What running the real models taught (none of it visible to fake-LLM tests):
- **The local manager picked 2,000-token budgets** for tasks needing 40,000 and runs died on the first tool step -> budgets now always come from the pack.
- Ollama aborts with "token repeat limit" now and then -> one retry on the same model with a different sampler (not for bad keys).
- Waiters now wrap up (no more tools) at 60% of budget so a task always ends with output.
- Writers put `[chunk:NOT FOUND IN THE DOCUMENTS]` inside citations (normalised), wrote "is assumed to be" (rejected), left statements uncited (rejected by `cite_every_claim`), invented dates (`ground_tool_inputs` refuses them and sends the model back to search), and invented quotes for absent clauses (caught, flagged, marked).
- My own mistakes, caught by checks: a vacuous route-protection test, a shadowed variable in the new waiter code, an eval harness crash on a malformed citation id, a grader that credited a section HEADING for "not found", and a per-claim rule that wrongly demanded a citation for an absence statement. All fixed with tests.
- The real flowing PDFs exposed three clause-detector bugs hand-made PDFs hid (ligatures, heading glued to its first clause, quoted definitions).

### Done-when (Phase 3)
- [x] 322 backend + 64 web tests pass; ruff, eslint, tsc clean; production build OK.
- [x] Nothing reachable without login (route sweep test with a mutation check; browser; curl; SSE and exports included).
- [x] A contract order completes end to end on local models only, behind a dead proxy, with login, approval and both exports: 394 connection samples saw only 127.0.0.1:11434 / 5432 / 6379. Also done through the real UI (login, upload, question, scene, approve, answer, downloads).
- [x] A misquoted clause is caught and rejected (tests; mutation-checked three ways); no unverified quote in any unflagged eval answer.
- [~] Eval targets: >= 6/8 correct MET (7/8); both unanswerable questions handled correctly NOT reliably met (Q6 flaky).
- [x] Markdown and PDF downloads open and contain the answer, sources, bill and disclaimer (looked at a rendered page; fetched from the UI).
- [x] User said "Phase 3 done" (2026-12-17).

### What you need to do / know
- **Run `cd backend && uv run python -m app.auth set-password`** to choose your owner password (I only used a throwaway one in test processes). Until then every API route answers 401.
- `.env` still holds your Gemini key; local-only mode never uses it. You may want to delete it.
- Known limits: scans unsupported (no OCR); Word auto-numbered clauses are cited by heading, not number; 8B-model reasoning across several clauses is weak; orders take minutes; single owner only; real contracts untested (synthetic corpus only); the approve button can appear before the scene finishes animating.

## 2026-12-17 — Phase 3 signed off; Phase 4 re-scoped and planned (not started)
User said "Phase 3 done". Phase 4 answers: pilot users = people who clone the repo (open resource), limits = queue AND quotas, Hindi skipped, fine-tuning deferred. This turns Phase 4 into open-source readiness (not hosted multi-user); plan and three open questions in `docs/PHASE4.md`. Checked first: no secrets or private paths in tracked files or history; commits are authored with your first name and a local machine-name email, not a real address (visible if the repo goes public); repo is private; **PyMuPDF is AGPL-3.0** and constrains the project licence.

## 2026-12-17 — Phase 4, steps 1–2: licence and audit
User answers: AGPL-3.0, macOS only (Linux documented as untested), limits per instance owner (no multi-user).
Step 1: `LICENSE` is the complete AGPL-3.0 text (copied verbatim from the copy PyMuPDF ships; not retyped), declared in `pyproject.toml` and `package.json`, README licence section, `scripts/check_licenses.py` (139 Python + 164 Node packages, all known and compatible; fails on unknown/incompatible) and `THIRD_PARTY_LICENSES.md`. **Found:** PyMuPDF 2.x pulled in `pymupdf4llm` and `pymupdf_layout`, which carry no licence metadata; pinned `pymupdf>=1.24,<2` (1.28.2), which removes them; all 322 existing tests pass on 1.28.2. Copyright line is "the Restaurant Agents contributors" (change it if you prefer a name).
Step 2: `app/repo_audit.py` + `scripts/audit_repo.py` scan the current files and every added line of the whole history for secrets, personal home paths and real email addresses (placeholders and documentation are not findings; tests cover both directions) and report commit-identity exposure. Result: 0 FAIL, 2 WARN, both the same thing: commits use a machine-name email (`....local`). My own notes had quoted it, which the audit caught; removed from files. **It stays in 30 commits of history** until you decide to rewrite history before publishing (destructive, so I will not do it unasked).
Tests: 346 backend.

## 2026-12-17 — Phase 4, step 3: queue and quotas (per instance owner)
Done: `RunGate` (FIFO, `MAX_CONCURRENT_RUNS`, default 1) in the worker: orders wait in line; **approval jobs bypass the gate** and a run that pauses for approval frees its slot (a human thinking time must not block the queue). `runs.tokens_used` (migration) recorded at the approval pause, at serve and on failure, so paused and failed orders count. Quotas: `DAILY_TOKEN_BUDGET` (2M) and `DAILY_ORDER_LIMIT` (50), UTC day; `POST /runs` refuses with 429 + `Retry-After` and a plain-English reason; `GET /usage`; `GET /runs/{id}` returns `ahead`. UI: usage line and refusal banner on the order form (button disabled), "Waiting in line: N orders ahead of yours" on the order page. Worker start fails orphaned `running` orders visibly (a crash must not leave a ghost holding a place in the queue).
Verified with the real worker: two orders, the second showed "Waiting in line: 1 order ahead of yours" and started at the same second the first paused for approval (15:59:40); the first order's 45,398 tokens were counted at the pause; killing the worker mid-run then restarting failed the orphan with a clear message and left a paused order untouched. Mutation-checked the gate and the refusal.
Limits: one worker only (each worker process has its own gate; documented); a single order can overshoot the daily budget by up to the per-run cap; UTC days; today's testing already used 47 of the default 50 orders.
Tests: 369 backend, 74 web.

## 2026-12-17 — Phase 4, steps 4–5: setup scripts and community docs
Step 4: `scripts/setup.sh` (idempotent; checks prerequisites and prints the exact fix, never installs system software; creates `.env` with mode 600; Docker services with `--wait`; pulls models only after asking; `uv sync` + migrations; `pnpm install`; owner password), `scripts/dev.sh` / `stop.sh` (only the processes it started, tracked in `logs/pids`), `Makefile`, portable `check_setup.sh` (macOS or Linux memory/disk, uses the configured Ollama address), configurable `POSTGRES_PORT` / `REDIS_PORT` / `API_PORT` / `WEB_PORT`. **Found by testing:** my first `dev.sh` hung anything waiting on its output (`make dev | tail`) because the `&` covered a wrapper that kept the caller's pipe open; fixed with `exec nohup … < /dev/null` and re-verified (returns in 4 s, double start refused, stop frees every port). `OLLAMA_BASE_URL` was documented but never read; now it is (adapter + scripts), tested, and verified with real chat and embedding calls. Unused hosted-model lines in `.env.example` are commented out.
Step 5: README rewritten for a newcomer (what it is and is not, requirements, 5-step quick start, config table, troubleshooting, licence), `SECURITY.md` (what "local-only" does and does not promise; do not expose it; report privately), `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, issue and PR templates, `docs/ARCHITECTURE.md`. `tests/test_docs.py` keeps them honest: every relative link resolves, every `make` target and script mentioned exists, every setting in the README table is in `.env.example` and actually read by the code, no active `.env.example` setting is unused (mutation-checked with a dead link and a fake target).
Tests: 381 backend, 74 web.

## 2026-12-17 — Phase 4, step 6: CI (and a real bug it led to)
`.github/workflows/ci.yml` (ubuntu, pgvector Postgres service, frozen installs, full git history) runs the SAME make targets as local: `make lint`, `make test`, `make licenses`, `make audit`; `dependabot.yml` for uv, npm and Actions. All four pass locally the way CI runs them (385 backend, 74 web, 0 audit FAIL). I cannot run GitHub Actions from here, so the workflow itself is **unverified until the first push to GitHub**; the commands it runs are verified.
**Bug found while preparing the migration check: `alembic upgrade head` failed on a brand-new database.** The quota migration I autogenerated earlier also contained `drop_table('checkpoints'…)` because my dev database already held LangGraph's checkpoint tables; on an empty database that crashed, and my `setup.sh` hid the error by sending it to /dev/null, so a newcomer would have had a silent half-setup. Fixed: the migration now only adds the column, Alembic ignores tables it does not own (`app/db/migration_filter.py`), `tests/test_migrations.py` migrates an EMPTY database, checks it equals the models, proves a model change without a migration is detected, and round-trips downgrade/upgrade; `setup.sh` and `dev.sh` now show migration errors and stop. (Side effect fixed: running Alembic in-process silenced other loggers; `disable_existing_loggers=False`.) On my own dev database that earlier migration had also dropped the checkpoint tables, which the app recreates on start; no data of a paused order was involved.
Tests: 386 backend, 74 web.

## 2026-12-17 — Phase 4 BUILT (open-source release), awaiting review
Fresh-clone proof, GitHub CI green, the real problems found (see `docs/PHASE4.md` section 8). Two more found at the very end by running the real CI: **`tsc` failed on a clean checkout** (Next's generated `LayoutProps` type lives in `.next`, created only after a dev server or build; my local runs and even my own fresh-clone test had started the dev server first) -> `pnpm typecheck` runs `next typegen` first; and **enabling Dependabot immediately opened 8 pull requests** (outside effect of my config; I constrained it so it no longer proposes PyMuPDF 2.x, which it closed itself; I merged and closed nothing).
Verified on GitHub Actions (ubuntu): lint, 386 backend tests, 74 web tests, licence check, audit — all green. Linux is therefore not entirely untested for the test suite, but `setup.sh`/`dev.sh` were only run on macOS.
Repo visibility: still PRIVATE.

## 2026-12-17 — Phase 4 signed off
User signed off Phase 4. Repo still PRIVATE. Open items left to the user: review or disable the 8 Dependabot PRs, decide on the commit-identity rewrite, enable private vulnerability reporting, fill in the repo URL and copyright line in the README, decide whether to add DEVELOP.md, then decide when to make the repo public. Phases 1 to 4 of the plan are complete; Hindi and fine-tuning were deferred or skipped by the user.

## 2026-12-20 — Published as open source: agent-brigade
Public at https://github.com/gajjarhitanshu/agent-brigade (AGPL-3.0). Decisions: name `agent-brigade` (the plain name "Brigade" is used by spinabot/brigade and brigadecore/brigade), licence kept AGPL-3.0 (PyMuPDF), history rewritten to the GitHub no-reply identity, Dependabot paused (config removed).
Done: Brigade-branded README with a demo GIF that is a REPLAY OF A REAL RUN (a contract question; one answer sent back by a code check; approved; served), recorded headless with `scripts/record_demo.py` (Chrome DevTools + ffmpeg; the recording is deterministic because the scene is a pure function of the event log); `packs/community/` (loader support, template that is tested so it cannot rot, README); a "Pack idea" issue template; UI and package renamed.
Publishing steps and checks: all 39 earlier commits rewritten to the no-reply email with filter-branch after a full bundle backup (final tree hash identical before and after; machine name found in 0 history lines; audit 0 FAIL / 0 WARN); published as a NEW repo so no old pull-request refs could keep the previous identity reachable; CI green on the new repo (lint, 392 backend tests, 74 web tests, licences, audit); then made public and verified anonymously (licence detected as AGPL-3.0, README and GIF served, clone works without credentials); private vulnerability reporting enabled; 12 topics set.
Bugs found on the way: the repo audit read a binary GIF as text and "found" an email in random bytes (now skips binary files, tested); the recording script raced React hydration on the login form (now settles and retries).
Left for the owner: starter issues, Discussions, the social preview image, a voiceover for the video, and posting. The old private repo `restaurant-agents` still holds the previous history and 8 Dependabot PRs; archive or delete it when ready (the local remote is named `old-private`).

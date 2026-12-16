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

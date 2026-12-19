<div align="center">

# 🍽️ Brigade

### Watch your AI agents work like a restaurant kitchen.

**An open-source multi-agent orchestrator with a live 2D restaurant UI.**
A manager agent takes your order, plans it, hires waiter agents, sends them to the kitchen (tools) and the pantry (your documents), reviews every dish at the pass, asks **you** to approve, and serves the result with a bill.

Runs **100% free on a laptop** with local models. **Your documents never leave your machine.**

[Quick start](#-quick-start) · [How it works](#-how-it-works) · [Write a pack](#-packs-teach-the-restaurant-a-new-menu) · [Roadmap](#-roadmap) · [Contribute](#-contributing)

![Brigade demo: a manager plans, waiters work, one answer is sent back, then approved and served with a bill](docs/demo.gif)

<sub>A replay of a real run on local models (a question about a services agreement), sped up about 3x by the catch-up queue. Nothing is staged: the scene is drawn from the run's stored events.</sub>

</div>

---

## Why Brigade?

Most agent frameworks are a black box: you send a prompt, wait, and hope. When something goes wrong, you dig through logs.

Brigade makes multi-agent work **visible**. Every step the system takes is an event, and every event is an animation:

| You see | What is really happening |
| --- | --- |
| The manager writes on the menu board | The orchestrator is producing a plan of sub-tasks |
| A new waiter walks in with a name tag | A sub-agent was created with a role, tools and a token budget |
| A waiter pulls a book from the pantry | A RAG lookup, with the source document named on the spine |
| A waiter walks to a kitchen station | A tool call is running (PDF parser, calculator, date calculator, search desk) |
| The manager sounds the alarm at the pass and a plate goes back | Review failed; the waiter retries with the reason |
| The manager carries the dish to the table and waits | Human approval needed |
| A receipt appears at the table | Time and tokens per agent, plus every source used |

**Nothing on screen is invented.** The restaurant is a pure function of the run's event log. Close the tab mid-run, reopen it, and it catches up to exactly where the run is; replay a finished run and it ends in exactly the same scene.

## When a team of agents beats one agent

One chat with one model is enough for many tasks. Brigade is built for the tasks where it isn't:

- **Breadth.** Work that splits into independent pieces runs in parallel, one waiter per piece.
- **Independent checking.** Code and a separate checker verify the writer's work: invented citations, misquoted clauses and invented dates are caught by code, not by the model grading itself.
- **Too big for one context.** Retrieval over many documents, with each claim tied to a clause and page.
- **A human in the loop.** Nothing is served until you approve it.

Anthropic's write-up of their orchestrator-worker research system is a good read on why this pattern works and what it costs: [How we built our multi-agent research system](https://www.anthropic.com/research/multi-agent-research-system).

## ✨ Features

- 🧑‍🍳 **Manager + waiters** on LangGraph: plan → hire → parallel work → review → approval → serve
- 🔁 **Review loop** with code-level safeguards: every `[chunk:id]` citation must be real, quotations must appear **word for word** in the clause they cite, every statement must be cited, dates and amounts fed to a calculation must come from the documents. Rejected work goes back with the reason; after the retries the answer is served **flagged**, never silently.
- 🙋 **Human-in-the-loop** approval before anything is served
- 📚 **RAG pantry:** hybrid keyword + vector search on pgvector, clause-aware chunking for PDF, DOCX, TXT and MD, every answer cites clause and page
- 📋 **Packs:** a use case is one YAML file (roles, tools, review checklist). Included: *Contract and policy Q&A* and a generic *Research* demo
- 💸 **Free and private by default:** local `qwen3:8b` + `nomic-embed-text` via Ollama; cloud tracing is off; a role can be pointed at any LiteLLM model if you choose
- 🧾 **The bill:** tokens and time per agent, and the sources used; **export** any answer as Markdown or PDF
- 📡 **Event stream:** every step is a typed event over SSE, stored in Postgres and replayable
- 🎨 **2D restaurant UI:** Next.js + PixiJS, flat-vector characters drawn in code (a Rive-ready interface is in place), a plain-text timeline beside it, a side panel per character, and a reduced-motion mode
- 🔐 **Private:** one owner password, everything listens on `127.0.0.1`, a queue and daily quotas so one Mac is not overloaded

## What this is not
- **Not legal advice.** Contract answers end with "This is an automated summary, not legal advice." An 8B local model can misread a clause even when its quotation is exactly right. The checks catch fabrication, not misunderstanding. Always open the cited clauses.
- **Not fast.** One order takes roughly 2 to 6 minutes on a 16 GB laptop, because the models run locally. Small local models are also weak at multi-clause reasoning; the contract evaluation scored 7 of 8 questions correct, and the repo says plainly where it fails ([docs/PHASE3.md](docs/PHASE3.md)).
- **Not multi-user and not for the internet.** One owner per copy; see [SECURITY.md](SECURITY.md).
- Scanned PDFs (images) are not supported. Word's automatic list numbers are not visible, so those clauses are cited by heading.

## 🚀 Quick start
**Needs:** [Docker](https://www.docker.com/products/docker-desktop/), [Ollama](https://ollama.com), [uv](https://docs.astral.sh/uv/) (installs Python 3.12 for you), Node 22 and pnpm, about 20 GB of disk and 16 GB of RAM. Tested on macOS (Apple silicon). The test suite also passes on Linux in CI, but the setup scripts are untested there. Windows is not supported.

```bash
git clone https://github.com/gajjarhitanshu/agent-brigade.git && cd agent-brigade
./scripts/setup.sh     # checks, creates .env, starts Docker services, pulls the models (~5.5 GB), installs everything, asks for an owner password
make dev               # starts the API, the worker and the web app in the background
```

Open **http://localhost:3000**, sign in, pick a pack, attach documents (PDF, DOCX, TXT, MD), ask a question, watch the restaurant, and approve the answer when the manager asks. Download it as Markdown or PDF from the result page.

No documents handy? `make samples` writes invented sample contracts and reports to `backend/samples/`. Try *"What is the Supplier's maximum liability, and are indirect losses excluded?"* with `contracts/northwind_msa.pdf`.

`make stop` stops the app (Docker and Ollama keep running). `make help` lists every command. `make check` tells you what is missing and the exact command to fix it. Logs are in `logs/`.

## ⚙️ Configuration (`.env`)
`./scripts/setup.sh` creates `.env` from `.env.example`. The file is readable only by you and is never committed.

| Setting | Default | Meaning |
|---|---|---|
| `LOCAL_CHAT_MODEL` / `LOCAL_EMBED_MODEL` | `ollama_chat/qwen3:8b` / `nomic-embed-text` | the local models. Do not use models larger than your RAM allows |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | where Ollama listens (only point it at a machine you trust) |
| `POSTGRES_PORT`, `REDIS_PORT`, `API_PORT`, `WEB_PORT` | 5432, 6379, 8000, 3000 | change these to run a second copy beside the first |
| `MAX_CONCURRENT_RUNS` | 1 | orders running at once; the rest wait in line ("2 orders ahead of yours") |
| `DAILY_TOKEN_BUDGET`, `DAILY_ORDER_LIMIT` | 2,000,000 / 50 | per-day allowance (UTC days). Orders beyond it are refused with the reset time |
| `OWNER_PASSWORD_HASH`, `SESSION_SECRET` | set by `make password` | login. Never edit by hand |
| `ALLOW_CLOUD_TRACING` | unset | Langfuse Cloud would receive your document text; keys alone do **not** turn it on |

Models per role live in `config/models.yaml` (the shipped file is local-only). Run **one** worker: each worker process has its own queue.

## 🧭 How it works
```
 Customer ──order──▶ Manager ──plan──▶ Menu board
                        │
            hires & assigns tasks (parallel)
        ┌───────────┬───────────┬───────────┐
     Waiter 1    Waiter 2    Waiter 3    Checker
        │           │           │           │
   Kitchen (tools)      Pantry (your documents)
        └───────────┴─────┬─────┴───────────┘
                     The pass (code checks + review) ──reject──▶ back to waiter
                          │ pass
                  Your approval ──▶ Served + bill
```

Every arrow is an event: `order.received`, `plan.created`, `waiter.hired`, `task.waiting`, `task.started`, `tool.called`, `knowledge.retrieved`, `task.completed`, `review.passed`, `review.rejected`, `approval.requested`, `approval.given`, `order.served`, `run.failed`.

**Stack:** FastAPI · LangGraph · LiteLLM · Arq · PostgreSQL + pgvector · Redis · Ollama · Next.js · PixiJS · XState. Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## 📋 Packs: teach the restaurant a new menu
A pack is the whole use case in one file. The manager may only hire roles the pack lists, and the pack sets each role's tools and token budget and the review rules.

```yaml
id: demo_research
name: Research and summarise documents
goal: Answer the user's question from the uploaded documents, with citations
max_waiters: 4
roles:
  - id: reader
    prompt: Extract the key facts relevant to the question from each document.
    tools: [pdf_parse]
    model: waiter
    token_budget: 20000
  - id: researcher
    prompt: Search the knowledge base for evidence; return quotes with chunk ids.
    tools: [kb_search]
    model: waiter
    token_budget: 20000
  - id: writer
    prompt: Write the answer from the findings. Every claim cites a chunk id.
    tools: []
    model: waiter
    token_budget: 15000
  - id: checker
    prompt: Reject any claim without a valid chunk id. List problems precisely.
    tools: [kb_search]
    model: waiter
    token_budget: 10000
review_checklist: [answers_the_question, every_claim_cited, no_contradictions]
output_template: answer.md
require_citations: true      # code rejects answers whose [chunk:id] citations are not real
```

Drop a pack in `packs/` (or `packs/community/`), restart, and it appears in the UI. Optional switches add more code-level checks: `verify_quotes`, `cite_every_claim`, `ground_tool_inputs`, `no_assumptions`, `allow_not_found`, and a `disclaimer`. See `packs/contract_qa.yaml` for all of them in use, and [packs/community/README.md](packs/community/README.md) to contribute one.

## 🗺️ Roadmap
- [x] Manager / waiter engine with review loop and approval
- [x] Hybrid RAG with citations, clause-aware chunking, DOCX
- [x] Event stream + exact replay
- [x] 2D restaurant scene
- [x] Contract and policy Q&A pack with quote verification
- [x] Markdown and PDF export, owner login, queue and quotas
- [ ] **Batch mode: "give it a pile, get a decision."** Fan out one waiter per chunk of 50+ files, return a ranked table with evidence (resumes, vendor quotes, contracts)
- [ ] **Side-by-side mode:** run the same order as a single agent and as the brigade, with a scorecard
- [ ] Web search tool (free, self-hostable)
- [ ] CSV / XLSX in and out for bulk data jobs
- [ ] Pack gallery in the UI
- [ ] Scanned-PDF (OCR) support, Hindi and other languages

## 🧪 Develop
```bash
make test      # backend and web tests (no real model is called)
make lint      # ruff, eslint, tsc
make eval      # the contract evaluation on the real local models, about 25 minutes
make licenses  # dependency licence check      make audit   # secrets and personal data scan
```
The build history, including what went wrong and why, is in [PROGRESS.md](PROGRESS.md) and `docs/PHASE*.md`.

## Troubleshooting
| Symptom | Fix |
|---|---|
| Login says *auth is not set up* | `make password`, then `make stop && make dev` |
| `make check` says Ollama is not running | `brew services start ollama` (or `ollama serve`) |
| An order never starts | another order may be running: the page says how many are ahead of yours |
| "Daily limit reached" | raise `DAILY_ORDER_LIMIT` / `DAILY_TOKEN_BUDGET` in `.env` or wait for 00:00 UTC |
| Answers are slow or time out | close other heavy apps; the 8B model wants about 16 GB RAM |
| An answer is **flagged** | the manager could not verify it after its retries. Read the cited clauses yourself; any unverifiable quotation is marked `UNVERIFIED` |
| Port already in use | change `API_PORT` / `WEB_PORT` / `POSTGRES_PORT` / `REDIS_PORT` in `.env` |

## 🤝 Contributing
Three ways to help, easiest first:

1. **Write a pack** for a job you know (hiring, procurement, legal review, research, content). Add it under `packs/community/` with a sample input. A pack is just YAML and prompts.
2. **Add a tool** (a kitchen station): implement one function in `backend/app/tools/` and register it.
3. **Improve the restaurant:** new character states, station animations, sound, themes.

Look for issues labelled `good first issue` and `pack idea`. Please run `make test` and `make lint` before opening a PR, and read [CONTRIBUTING.md](CONTRIBUTING.md). A change to prompts, retrieval or review rules should come with `make eval` results, including anything that got worse.

## ⭐ If this helped you
Star the repo. It helps other people find it, and it tells me which direction to keep building.

## Licence
Copyright (C) 2026 the Brigade contributors. Licensed under the **GNU Affero General Public License v3.0** (`LICENSE`).
It depends on PyMuPDF, which is AGPL-3.0 as well; the other dependencies are permissive or LGPL/MPL libraries (`THIRD_PARTY_LICENSES.md`,
checked by `scripts/check_licenses.py`). If you run a modified copy as a service for other people, the AGPL requires you to offer them your source.
This is not legal advice.

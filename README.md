# Restaurant Agents

A private, local-first **multi-agent question-answering system** with a restaurant on screen. You hand a **manager** a question and some documents.
It plans the work, hires **waiters** (sub-agents) to read, search and calculate, checks everything they bring back against strict rules, asks
**you** to approve, and then serves a cited answer with a bill. Everything runs on your own computer with free, local models. **No document
ever leaves your machine.**

![The manager carries the dish to the table and waits for your approval](docs/phase2-awaiting-approval.jpg)

- **Cited answers.** Every statement points to a clause and page in your documents. Quotations are checked by code, word for word.
- **A watchable kitchen.** A 2D scene replays every event as it happens (plan, hiring, tool use, review, approval) beside a plain-text timeline.
- **Private by design.** Local models through Ollama, a database that listens on `127.0.0.1` only, one owner password, no cloud tracing.
- **Packs.** A use case is a YAML file (roles, tools, review rules). Included: *Contract and policy Q&A* and a generic *Research* demo.
- **Free.** No paid service anywhere.

## What this is not
- **Not legal advice.** Contract answers end with "This is an automated summary, not legal advice." An 8B local model can misread a clause even
  when its quotation is exactly right. The checks catch fabrication, not misunderstanding. Always open the cited clauses.
- **Not fast.** One order takes roughly 2 to 6 minutes on a 16 GB laptop, because the models run locally.
- **Not multi-user.** One owner per copy. Run your own copy; do not expose it to the internet (see [SECURITY.md](SECURITY.md)).
- Scanned PDFs (images) are not supported. Word files work; Word's automatic list numbers are not visible, so those clauses are cited by heading.

## Requirements
Tested on **macOS (Apple silicon, 16 GB RAM)**. Linux should work but is untested. Windows is not supported.

| Need | Why | Install |
|---|---|---|
| [Docker](https://www.docker.com/products/docker-desktop/) | Postgres (pgvector) and Redis | Docker Desktop |
| [Ollama](https://ollama.com) | the local models (about 5.5 GB download) | `brew install ollama && brew services start ollama` |
| [uv](https://docs.astral.sh/uv/) | Python 3.12 and the backend | `brew install uv` |
| Node 22 and pnpm | the web app | `brew install node@22`, then `corepack enable` |

About 20 GB of free disk and 16 GB of RAM. `make check` tells you what is missing and the exact command to fix it.

## Quick start
```bash
git clone <this repository's URL> restaurant-agents && cd restaurant-agents
./scripts/setup.sh     # checks, creates .env, starts Docker services, pulls the models, installs everything, asks you for an owner password
make dev               # starts the API, the worker and the web app in the background
```
Open **http://localhost:3000**, sign in with the password you chose, pick a pack, attach documents (PDF, DOCX, TXT, MD), ask a question, watch the
restaurant, and approve the answer when the manager asks. Download it as Markdown or PDF from the result page.

No documents handy? `make samples` writes invented sample contracts and reports to `backend/samples/`. Try *"How many days' written notice is
needed to terminate the Northwind services agreement for convenience?"* with `northwind_msa.pdf`.

`make stop` stops the app (Docker and Ollama keep running). `make help` lists every command. Logs are in `logs/`.

## Configuration (`.env`)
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

## How it works
```
upload -> parse -> clause-aware chunks -> embed (nomic-embed-text) -> pgvector + full-text index
order  -> Arq job (waits its turn) -> LangGraph:
   intake -> plan (manager) -> hire -> waiters work in parallel -> review (manager + code checks)
          -> assemble -> pause for your approval -> serve (answer, sources, bill)
every step is an event, streamed over SSE; the page replays them, so a reload loses nothing
```
Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). The packs are in `packs/`; a pack can switch on code-level safeguards:
`require_citations`, `verify_quotes` (quotes must appear word for word in the cited clause), `cite_every_claim`, `ground_tool_inputs`
(dates and amounts fed to a calculation must come from the documents), `no_assumptions`, `allow_not_found`.

## Develop
```bash
make test      # backend and web tests (no real model is called)
make lint      # ruff, eslint, tsc
make eval      # the contract evaluation on the real local models, about 25 minutes
make licenses  # dependency licence check      make audit   # secrets and personal data scan
```
See [CONTRIBUTING.md](CONTRIBUTING.md). The build history, including what went wrong and why, is in [PROGRESS.md](PROGRESS.md) and `docs/PHASE*.md`.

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

## Licence
Copyright (C) 2026 the Restaurant Agents contributors. Licensed under the **GNU Affero General Public License v3.0** (`LICENSE`).
It depends on PyMuPDF, which is AGPL-3.0 as well; the other dependencies are permissive or LGPL/MPL libraries (`THIRD_PARTY_LICENSES.md`,
checked by `scripts/check_licenses.py`). If you run a modified copy as a service for other people, the AGPL requires you to offer them your source.
This is not legal advice.

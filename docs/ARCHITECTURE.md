# Architecture

One page. Detailed design history is in `docs/PHASE*.md` and `PROGRESS.md`.

## Processes
| Process | Role |
|---|---|
| API (FastAPI) | login, documents, orders, event stream (SSE), approval, exports, usage. Every route except `/health` and `/auth/*` needs the owner session |
| Worker (Arq) | runs orders. A gate allows `MAX_CONCURRENT_RUNS` at a time; approval jobs bypass it |
| Web (Next.js) | order form, the PixiJS restaurant, the text timeline, the answer and downloads |
| Postgres + pgvector | runs, events, documents, chunks (vector + full-text), LangGraph checkpoints |
| Redis | the job queue, event pub/sub, login lockout counters |
| Ollama | the chat model (waiters and manager) and the embedding model |

## One order
1. `POST /runs` checks the daily quota, stores the run (`queued`) and enqueues a job.
2. The worker waits for the gate, then runs a LangGraph: `intake -> plan -> hire -> dispatch <-> waiters -> review -> assemble -> approval -> serve`.
3. The **manager** (a model) writes a JSON plan using only the pack's roles. **Waiters** run their tasks in parallel where the plan allows,
   each with its role prompt, allowed tools and token budget (budgets come from the pack, never from the manager).
4. **Code checks run before the manager's review**: cited chunk ids must exist, quotations must appear word for word in their chunk, every
   statement must carry a citation, tool inputs must be grounded in the documents, answers may not rest on admitted assumptions.
   A rejection sends only the affected tasks back with the reason. After the allowed retries the answer is served **flagged**, and unverifiable quotations are marked.
5. The run pauses for approval (the slot is freed), then `serve` produces the answer, sources, bill and exports.

## Events are the single source of truth
Every step emits an event (`seq` strictly increasing per run), stored in Postgres and published on Redis. The page loads stored events and then
follows live ones, so reloading loses nothing. The restaurant scene is a **pure function of the events**: a reducer turns them into a world, a choreographer
turns each event into animation beats, an XState queue plays them in order (catching up at 2 to 4 times speed), and after every event the scene snaps to the exact world,
so a replay always ends where a live run did.

## Where to look
`backend/app/engine` (graph, manager, waiter, quotes, claims, grounding, gate) · `backend/app/knowledge` (parsing, clause detection, search) ·
`backend/app/tools` · `packs/` · `web/src/scene` (world, choreography, playback, characters) · `config/models.yaml`.

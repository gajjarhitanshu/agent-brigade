"""Evaluation: questions over sample PDFs, run through the REAL engine and models.

    uv run python -m app.evals [--pack demo_research|contract_qa] [--only N] [--strict]

Needs: docker compose up -d, Ollama running, GEMINI_API_KEY in .env. Slow (minutes per question).
Grades each answer on the demo pack's review checklist items (deterministic checks, see grade.py).
"""
import argparse
import asyncio
import tempfile
import time
from collections import defaultdict
from pathlib import Path

from app.deps import build_deps
from app.engine.quotes import verify_quotes
from app.engine.runner import resume_order, run_order
from app.engine.runs import create_run, get_run
from app.engine.state import cited_ids
from app.evals.contract_corpus import CONTRACT_QUESTIONS, write_contracts
from app.evals.grade import grade, grade_contract
from app.evals.samples import QUESTIONS, write_samples
from app.events.schema import EventType as T

PACKS = {"demo_research": (write_samples, QUESTIONS), "contract_qa": (write_contracts, CONTRACT_QUESTIONS)}


async def independent_quote_problems(deps, answer: str, chunk_ids: list[str]) -> int:
    """Re-check the quotes against the chunk text stored in the DATABASE, not the engine's own state."""
    import uuid

    from sqlalchemy import select

    from app.db.models import Chunk
    if not chunk_ids:
        return len(verify_quotes(answer, {}))
    real = []
    for c in chunk_ids:
        try:
            real.append(uuid.UUID(c))
        except ValueError:
            continue            # a malformed citation id is simply a quote that cannot be verified
    async with deps.sessions() as s:
        rows = (await s.execute(select(Chunk.id, Chunk.text).where(Chunk.id.in_(real)))).all() if real else []
    return len(verify_quotes(answer, {str(i): t for i, t in rows}))


async def run_question(deps, pack: str, doc_ids: list[str], q: dict) -> dict:
    t0 = time.time()
    run = await create_run(deps.sessions, pack, q["q"], doc_ids)
    await run_order(deps, run.id)
    if (await get_run(deps.sessions, run.id)).status == "awaiting_approval":
        await resume_order(deps, run.id)  # the eval plays the human who approves
    row = await get_run(deps.sessions, run.id)
    events = await deps.bus.list_after(run.id)
    rejects = [e for e in events if e.type == T.REVIEW_REJECTED]
    out = {"seconds": time.time() - t0, "status": row.status, "rejections": len(rejects), "run_id": str(run.id)}
    if row.status != "served":
        return out | {"error": (row.result or {}).get("error", row.status), "grades": None}
    r = row.result
    out["tokens"] = r["bill"]["tokens"]
    gave_up = any(e.payload.get("giving_up") for e in rejects)
    if pack == "contract_qa":
        indep = await independent_quote_problems(deps, r["raw_answer"], cited_ids(r["raw_answer"]))
        out["grades"] = grade_contract(raw_answer=r["raw_answer"], sources=r["sources"], question=q, flagged=r["flagged"], gave_up=gave_up,
                                       unverified_quotes=r.get("unverified_quotes", 0), independent_quote_problems=indep)
    else:
        out["grades"] = grade(raw_answer=r["raw_answer"], sources=r["sources"], expect=q["expect"], doc=q["doc"],
                              flagged=r["flagged"], gave_up=gave_up)
    out["answer"] = r["raw_answer"]
    return out


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", default="demo_research", choices=sorted(PACKS))
    ap.add_argument("--only", type=int, nargs="+", help="run only these question numbers (1-based)")
    ap.add_argument("--strict", action="store_true", help="exit 1 if any check fails")
    args = ap.parse_args()
    writer, all_questions = PACKS[args.pack]
    numbered = [(i, q) for i, q in enumerate(all_questions, 1) if not args.only or i in args.only]

    deps, close = await build_deps()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            docs = [await deps.kb.ingest(p.name, p.read_bytes()) for p in writer(Path(tmp))]
        doc_ids = [str(d.id) for d, _ in docs]
        print(f"Knowledge base: {', '.join(d.name for d, _ in docs)}\n")
        totals: dict[str, list[bool]] = defaultdict(list)
        crashed = 0
        questions = [q for _, q in numbered]
        for i, q in numbered:
            print(f"Q{i}. {q['q']}")
            res = await run_question(deps, args.pack, doc_ids, q)
            if res["grades"] is None:
                crashed += 1
                print(f"   RUN FAILED: {res['error']}\n")
                continue
            for item, (ok, why) in res["grades"].items():
                totals[item].append(ok)
                print(f"   {'PASS' if ok else 'FAIL'}  {item:<22} {why}")
            print(f"   {res['seconds']:.0f}s, {res['tokens']} tokens, {res['rejections']} review rejection(s)\n"
                  f"   answer: {res['answer'][:300]!r}\n")
        print("Summary")
        for item, oks in totals.items():
            print(f"   {item:<22} {sum(oks)}/{len(oks)}")
        if crashed:
            print(f"   runs failed            {crashed}/{len(questions)}")
        failed = crashed or any(not ok for oks in totals.values() for ok in oks)
        return 1 if (args.strict and failed) else 0
    finally:
        await close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

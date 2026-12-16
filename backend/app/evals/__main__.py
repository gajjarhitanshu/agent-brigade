"""Evaluation: 5 questions over 3 sample PDFs, run through the REAL engine and models.

    uv run python -m app.evals [--only N] [--strict]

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
from app.engine.runner import resume_order, run_order
from app.engine.runs import create_run, get_run
from app.evals.grade import grade
from app.evals.samples import QUESTIONS, write_samples
from app.events.schema import EventType as T

PACK = "demo_research"


async def run_question(deps, doc_ids: list[str], q: dict) -> dict:
    t0 = time.time()
    run = await create_run(deps.sessions, PACK, q["q"], doc_ids)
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
    out["grades"] = grade(raw_answer=r["raw_answer"], sources=r["sources"], expect=q["expect"], doc=q["doc"],
                          flagged=r["flagged"], gave_up=any(e.payload.get("giving_up") for e in rejects))
    out["answer"] = r["raw_answer"]
    return out


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", type=int, help="run only question N (1-based)")
    ap.add_argument("--strict", action="store_true", help="exit 1 if any check fails")
    args = ap.parse_args()
    questions = [QUESTIONS[args.only - 1]] if args.only else QUESTIONS

    deps, close = await build_deps()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            docs = [await deps.kb.ingest(p.name, p.read_bytes()) for p in write_samples(Path(tmp))]
        doc_ids = [str(d.id) for d, _ in docs]
        print(f"Knowledge base: {', '.join(d.name for d, _ in docs)}\n")
        totals: dict[str, list[bool]] = defaultdict(list)
        crashed = 0
        for i, q in enumerate(questions, start=args.only or 1):
            print(f"Q{i}. {q['q']}")
            res = await run_question(deps, doc_ids, q)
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

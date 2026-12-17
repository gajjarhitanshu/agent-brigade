import uuid

from langgraph.types import Command

from app.engine.graph import build_graph
from app.engine.runs import get_run, run_documents, set_status
from app.engine.state import Deps, RunCtx
from app.events.schema import EventType

CONFIG = {"recursion_limit": 100}


async def _context(deps: Deps, run_id: uuid.UUID) -> RunCtx:
    run = await get_run(deps.sessions, run_id)
    if run is None:
        raise LookupError(f"run {run_id} not found")
    pack = deps.packs.get(run.pack_id)
    if pack is None:
        raise LookupError(f"pack '{run.pack_id}' not found")
    docs = await run_documents(deps.sessions, run.document_ids)
    return RunCtx(deps=deps, run_id=run_id, pack=pack, question=run.question, docs=docs)


async def _fail(deps: Deps, run_id: uuid.UUID, e: Exception, tokens: int | None = None) -> None:
    msg = str(e) or type(e).__name__
    await set_status(deps.sessions, run_id, "failed", {"error": msg}, tokens=tokens)
    await deps.bus.emit(run_id, EventType.RUN_FAILED, agent_id="manager", payload={"message": msg})


async def run_order(deps: Deps, run_id: uuid.UUID) -> None:
    """Run one order until it needs approval (or fails). Never raises: failures become run.failed."""
    rc = None
    try:
        rc = await _context(deps, run_id)
        await set_status(deps.sessions, run_id, "running")
        graph = build_graph(rc, deps.checkpointer)
        await graph.ainvoke({"question": rc.question}, config={**CONFIG, "configurable": {"thread_id": str(run_id)}})
    except Exception as e:  # noqa: BLE001 - last line of defence; the UI needs a readable failure
        await _fail(deps, run_id, e, tokens=rc.ledger.total if rc else None)


async def resume_order(deps: Deps, run_id: uuid.UUID) -> None:
    """Continue a run that was paused for approval."""
    try:
        rc = await _context(deps, run_id)
        graph = build_graph(rc, deps.checkpointer)
        await graph.ainvoke(Command(resume={"approved": True}),
                            config={**CONFIG, "configurable": {"thread_id": str(run_id)}})
    except Exception as e:  # noqa: BLE001
        await _fail(deps, run_id, e)

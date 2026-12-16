import uuid

from app.engine.graph import build_graph
from app.engine.runs import get_run, run_documents, set_status
from app.engine.state import Deps, RunCtx
from app.events.schema import EventType


async def run_order(deps: Deps, run_id: uuid.UUID) -> None:
    """Run one order to completion. Never raises: any failure becomes a run.failed event."""
    try:
        run = await get_run(deps.sessions, run_id)
        if run is None:
            raise LookupError(f"run {run_id} not found")
        pack = deps.packs.get(run.pack_id)
        if pack is None:
            raise LookupError(f"pack '{run.pack_id}' not found")
        docs = await run_documents(deps.sessions, run.document_ids)
        rc = RunCtx(deps=deps, run_id=run_id, pack=pack, question=run.question, docs=docs)
        await set_status(deps.sessions, run_id, "running")
        graph = build_graph(rc)
        await graph.ainvoke({"question": run.question},
                            config={"configurable": {"thread_id": str(run_id)}, "recursion_limit": 100})
    except Exception as e:  # noqa: BLE001 - last line of defence; the UI needs a readable failure
        msg = str(e) or type(e).__name__
        await set_status(deps.sessions, run_id, "failed", {"error": msg})
        await deps.bus.emit(run_id, EventType.RUN_FAILED, agent_id="manager", payload={"message": msg})

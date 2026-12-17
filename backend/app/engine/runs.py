import uuid

from sqlalchemy import select, update

from app.db.models import Document, Run


async def create_run(sessions, pack_id: str, question: str, document_ids: list[str]) -> Run:
    run = Run(pack_id=pack_id, question=question, document_ids=document_ids)
    async with sessions() as s, s.begin():
        s.add(run)
    return run


async def get_run(sessions, run_id: uuid.UUID) -> Run | None:
    async with sessions() as s:
        return (await s.execute(select(Run).where(Run.id == run_id))).scalar_one_or_none()


async def set_status(sessions, run_id: uuid.UUID, status: str, result: dict | None = None, tokens: int | None = None) -> None:
    values = {"status": status} | ({"result": result} if result is not None else {}) | ({"tokens_used": tokens} if tokens is not None else {})
    async with sessions() as s, s.begin():
        await s.execute(update(Run).where(Run.id == run_id).values(**values))


async def claim_approval(sessions, run_id: uuid.UUID) -> bool:
    """Atomically move awaiting_approval -> approved. False if the run is not waiting (double click, wrong state)."""
    async with sessions() as s, s.begin():
        res = await s.execute(update(Run).where(Run.id == run_id, Run.status == "awaiting_approval")
                              .values(status="approved").returning(Run.id))
        return res.first() is not None


ORPHAN_MESSAGE = "The worker stopped or restarted while this order was running. Place the order again."


async def fail_orphans(deps) -> list[uuid.UUID]:
    """At worker start, no order can really be running: any run still marked 'running' lost its worker. Fail it visibly
    (so the page shows why, and it stops holding a place in the queue). Waiting and paused runs are untouched."""
    from app.events.schema import EventType
    async with deps.sessions() as s, s.begin():
        rows = (await s.execute(update(Run).where(Run.status == "running")
                                .values(status="failed", result={"error": ORPHAN_MESSAGE}).returning(Run.id))).all()
    ids = [r[0] for r in rows]
    for rid in ids:
        await deps.bus.emit(rid, EventType.RUN_FAILED, agent_id="manager", payload={"message": ORPHAN_MESSAGE})
    return ids


async def run_documents(sessions, document_ids: list[str]) -> list[dict]:
    """Documents for a run, with the stored file name that pdf_parse can open."""
    if not document_ids:
        return []
    from pathlib import Path
    ids = [uuid.UUID(i) for i in document_ids]
    async with sessions() as s:
        rows = (await s.execute(select(Document).where(Document.id.in_(ids)))).scalars().all()
    return [{"id": str(d.id), "name": d.name, "stored": f"{d.file_hash}{Path(d.name).suffix.lower()}"} for d in rows]

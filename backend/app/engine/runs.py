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


async def set_status(sessions, run_id: uuid.UUID, status: str, result: dict | None = None) -> None:
    values = {"status": status} | ({"result": result} if result is not None else {})
    async with sessions() as s, s.begin():
        await s.execute(update(Run).where(Run.id == run_id).values(**values))


async def claim_approval(sessions, run_id: uuid.UUID) -> bool:
    """Atomically move awaiting_approval -> approved. False if the run is not waiting (double click, wrong state)."""
    async with sessions() as s, s.begin():
        res = await s.execute(update(Run).where(Run.id == run_id, Run.status == "awaiting_approval")
                              .values(status="approved").returning(Run.id))
        return res.first() is not None


async def run_documents(sessions, document_ids: list[str]) -> list[dict]:
    """Documents for a run, with the stored file name that pdf_parse can open."""
    if not document_ids:
        return []
    from pathlib import Path
    ids = [uuid.UUID(i) for i in document_ids]
    async with sessions() as s:
        rows = (await s.execute(select(Document).where(Document.id.in_(ids)))).scalars().all()
    return [{"id": str(d.id), "name": d.name, "stored": f"{d.file_hash}{Path(d.name).suffix.lower()}"} for d in rows]

import uuid

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.engine.runs import claim_approval, create_run, get_run
from app.export import build_markdown, build_pdf, filename

router = APIRouter()


class OrderIn(BaseModel):
    pack_id: str
    question: str = Field(min_length=3)
    document_ids: list[uuid.UUID] = []


@router.get("/packs")
async def list_packs(request: Request):
    return [{"id": p.id, "name": p.name, "goal": p.goal, "inputs": p.inputs}
            for p in request.app.state.deps.packs.values()]


@router.post("/runs")
async def create(order: OrderIn, request: Request):
    deps = request.app.state.deps
    if order.pack_id not in deps.packs:
        raise HTTPException(404, f"unknown pack '{order.pack_id}'")
    known = {str(d.id) for d in await deps.kb.list_documents()}
    missing = [str(d) for d in order.document_ids if str(d) not in known]
    if missing:
        raise HTTPException(422, f"unknown document ids: {missing}")
    run = await create_run(deps.sessions, order.pack_id, order.question, [str(d) for d in order.document_ids])
    await request.app.state.queue.enqueue_job("run_order_job", str(run.id), _job_id=str(run.id))
    return {"id": str(run.id), "status": run.status}


@router.post("/runs/{run_id}/approve")
async def approve(run_id: uuid.UUID, request: Request):
    deps = request.app.state.deps
    if await get_run(deps.sessions, run_id) is None:
        raise HTTPException(404, "run not found")
    if not await claim_approval(deps.sessions, run_id):
        raise HTTPException(409, "run is not waiting for approval")
    await request.app.state.queue.enqueue_job("resume_order_job", str(run_id), _job_id=f"{run_id}-resume")
    return {"id": str(run_id), "status": "approved"}


@router.get("/runs/{run_id}")
async def get(run_id: uuid.UUID, request: Request):
    run = await get_run(request.app.state.deps.sessions, run_id)
    if run is None:
        raise HTTPException(404, "run not found")
    return {"id": str(run.id), "status": run.status, "pack_id": run.pack_id, "question": run.question,
            "result": run.result}


@router.get("/runs/{run_id}/export.{ext}")
async def export(run_id: uuid.UUID, ext: str, request: Request):
    """Download the finished answer. Only served runs have something to export."""
    if ext not in ("md", "pdf"):
        raise HTTPException(404, "export formats: md, pdf")
    deps = request.app.state.deps
    run = await get_run(deps.sessions, run_id)
    if run is None:
        raise HTTPException(404, "run not found")
    if run.status != "served" or not run.result:
        raise HTTPException(409, f"run is '{run.status}'; only served runs can be exported")
    pack = deps.packs.get(run.pack_id)
    if pack is None:
        raise HTTPException(404, f"pack '{run.pack_id}' not found")
    text = build_markdown(run, pack, await deps.bus.list_after(run_id))
    if ext == "md":
        body, media = text.encode(), "text/markdown; charset=utf-8"
    else:
        body, media = build_pdf(text, footer=pack.disclaimer), "application/pdf"
    return Response(body, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="{filename(run, pack, ext)}"', "Cache-Control": "no-store"})

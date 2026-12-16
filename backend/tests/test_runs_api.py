import uuid
from types import SimpleNamespace as NS_

import httpx
from fastapi import FastAPI

from app.api import runs
from app.engine.runs import create_run, set_status


class FakeQueue:
    def __init__(self):
        self.jobs = []

    async def enqueue_job(self, name, *args, **kw):
        self.jobs.append((name, args, kw))


async def test_approve_endpoint_is_single_shot(bus):
    deps = NS_(sessions=bus.sessions, packs={})
    app = FastAPI()
    app.include_router(runs.router)
    app.state.deps, app.state.queue = deps, FakeQueue()
    run = await create_run(bus.sessions, "demo_research", "q?", [])
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.post(f"/runs/{run.id}/approve")).status_code == 409  # not waiting yet
        await set_status(bus.sessions, run.id, "awaiting_approval")
        assert (await c.post(f"/runs/{run.id}/approve")).json()["status"] == "approved"
        assert (await c.post(f"/runs/{run.id}/approve")).status_code == 409  # double click
        assert (await c.post(f"/runs/{uuid.uuid4()}/approve")).status_code == 404
    assert [j[0] for j in app.state.queue.jobs] == ["resume_order_job"]


async def test_create_run_validates(bus):
    from app.packs.schema import Pack  # noqa: F401
    deps = NS_(sessions=bus.sessions, packs={"p": object()}, kb=NS_(list_documents=_no_docs))
    app = FastAPI()
    app.include_router(runs.router)
    app.state.deps, app.state.queue = deps, FakeQueue()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.post("/runs", json={"pack_id": "zz", "question": "hello?"})).status_code == 404
        bad = {"pack_id": "p", "question": "hello?", "document_ids": [str(uuid.uuid4())]}
        assert (await c.post("/runs", json=bad)).status_code == 422
        ok = await c.post("/runs", json={"pack_id": "p", "question": "hello?"})
        assert ok.status_code == 200
        got = (await c.get(f"/runs/{ok.json()['id']}")).json()
        assert got["status"] == "queued" and got["result"] is None
    assert app.state.queue.jobs[0][0] == "run_order_job"


async def _no_docs():
    return []

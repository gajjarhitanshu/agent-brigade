import asyncio

import httpx
from fastapi import FastAPI

from app.api import events
from app.events.schema import EventType as T
from app.events.stream import stream_events


async def test_seq_strictly_increasing_under_concurrency(bus, run_id):
    evs = await asyncio.gather(*[bus.emit(run_id, T.TASK_STARTED, task_id=f"t{i}") for i in range(10)])
    assert sorted(e.seq for e in evs) == list(range(1, 11))
    stored = await bus.list_after(run_id)
    assert [e.seq for e in stored] == list(range(1, 11))


async def test_list_after(bus, run_id):
    for _ in range(3):
        await bus.emit(run_id, T.TASK_STARTED)
    assert [e.seq for e in await bus.list_after(run_id, 1)] == [2, 3]


async def test_publish_goes_to_redis(bus, run_id):
    ps = bus.redis.pubsub()
    await ps.subscribe(f"run:{run_id}")
    await bus.emit(run_id, T.ORDER_RECEIVED, payload={"a": 1})
    msg = None
    for _ in range(20):
        msg = await ps.get_message(ignore_subscribe_messages=True, timeout=0.1)
        if msg:
            break
    assert msg and b'"order.received"' in msg["data"]


async def test_stream_replays_then_goes_live(bus, run_id):
    await bus.emit(run_id, T.ORDER_RECEIVED)
    await bus.emit(run_id, T.PLAN_CREATED)

    async def collect():
        return [e async for e in stream_events(bus, run_id, after=0, keepalive=0.2) if e]

    task = asyncio.create_task(collect())
    await asyncio.sleep(0.3)
    await bus.emit(run_id, T.TASK_STARTED)
    await bus.emit(run_id, T.ORDER_SERVED)
    got = await asyncio.wait_for(task, 5)
    assert [e.seq for e in got] == [1, 2, 3, 4]


async def test_stream_after_skips_seen(bus, run_id):
    for t in (T.ORDER_RECEIVED, T.PLAN_CREATED, T.RUN_FAILED):
        await bus.emit(run_id, t)
    got = [e async for e in stream_events(bus, run_id, after=1) if e]
    assert [e.seq for e in got] == [2, 3]


async def test_sse_endpoint(bus, run_id):
    app = FastAPI()
    app.include_router(events.router)
    app.state.bus = bus
    await bus.emit(run_id, T.ORDER_RECEIVED)
    await bus.emit(run_id, T.ORDER_SERVED)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get(f"/runs/{run_id}/events?after=1")
    assert r.status_code == 200
    assert "event: order.served" in r.text and "order.received" not in r.text

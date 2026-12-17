import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS

import httpx
import pytest
from fastapi import FastAPI

from app import worker
from app.api import runs as runs_api
from app.config import settings
from app.db.models import Run
from app.engine.gate import RunGate
from app.quota import day_bounds, get_usage, queue_ahead

NOW = datetime(2026, 12, 17, 15, 30, tzinfo=UTC)


# ---------- the gate ----------
async def test_gate_runs_at_most_limit_at_once_and_serves_in_arrival_order():
    gate, log, active, peak = RunGate(1), [], [0], [0]

    async def job(i):
        async with gate:
            active[0] += 1; peak[0] = max(peak[0], active[0]); log.append(i)
            await asyncio.sleep(0.02)
            active[0] -= 1

    tasks = []
    for i in range(5):
        tasks.append(asyncio.create_task(job(i)))
        await asyncio.sleep(0)               # arrive in order
    await asyncio.gather(*tasks)
    assert log == [0, 1, 2, 3, 4] and peak[0] == 1


async def test_gate_with_limit_two_and_live_counters():
    gate, seen, release = RunGate(2), [], asyncio.Event()

    async def job():
        async with gate:
            seen.append((gate.running, gate.waiting))
            await release.wait()

    tasks = [asyncio.create_task(job()) for _ in range(4)]
    await asyncio.sleep(0.05)
    assert gate.running == 2 and gate.waiting == 2
    release.set()
    await asyncio.gather(*tasks)
    assert gate.running == 0 and gate.waiting == 0


async def test_gate_frees_the_slot_after_a_failure_and_a_cancelled_waiter_leaves_the_line():
    gate = RunGate(1)
    with pytest.raises(RuntimeError):
        async with gate:
            raise RuntimeError("boom")
    assert gate.running == 0                                   # the failed job released its slot

    await gate.__aenter__()                                    # hold the only slot
    waiter = asyncio.create_task(gate.__aenter__())
    await asyncio.sleep(0)
    assert gate.waiting == 1
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    assert gate.waiting == 0 and gate.running == 1             # the cancelled order left the line without taking a slot
    await gate.__aexit__(None, None, None)
    async with gate:                                           # and the gate still works
        assert gate.running == 1


def test_gate_rejects_a_nonsense_limit():
    with pytest.raises(ValueError):
        RunGate(0)


async def test_worker_gates_orders_but_never_approvals(monkeypatch):
    order, resumed = [], []

    async def fake_run(deps, run_id):
        order.append(("start", str(run_id)[:2])); await asyncio.sleep(0.05); order.append(("end", str(run_id)[:2]))

    async def fake_resume(deps, run_id):
        resumed.append(run_id)

    monkeypatch.setattr(worker, "run_order", fake_run)
    monkeypatch.setattr(worker, "resume_order", fake_resume)
    ctx = {"deps": object(), "gate": RunGate(1)}
    a, b = uuid.UUID(int=0xAA << 120), uuid.UUID(int=0xBB << 120)
    t1 = asyncio.create_task(worker.run_order_job(ctx, str(a))); await asyncio.sleep(0)
    t2 = asyncio.create_task(worker.run_order_job(ctx, str(b))); await asyncio.sleep(0.01)
    await worker.resume_order_job(ctx, str(a))            # an approval must not wait behind the running order
    assert resumed == [a] and not t1.done()
    await asyncio.gather(t1, t2)
    assert order == [("start", "aa"), ("end", "aa"), ("start", "bb"), ("end", "bb")]


def test_worker_allows_more_job_slots_than_runs_so_waiting_orders_and_approvals_are_not_starved():
    assert worker.WorkerSettings.max_jobs >= settings.max_concurrent_runs + 2
    assert worker.WorkerSettings.job_timeout >= 3600


# ---------- usage and quota ----------
async def add_run(bus, *, created=NOW, tokens=0, status="served"):
    rid = uuid.uuid4()
    async with bus.sessions() as s, s.begin():
        s.add(Run(id=rid, pack_id="p", question="q?", status=status, tokens_used=tokens, created_at=created))
    return rid


async def usage(bus, **kw):
    return await get_usage(bus.sessions, now=NOW, token_budget=kw.get("budget", 1000), order_limit=kw.get("orders", 3), max_concurrent=kw.get("conc", 1))


def test_day_bounds_are_utc_midnights():
    start, end = day_bounds(datetime(2026, 12, 17, 23, 59, tzinfo=UTC))
    assert (start.hour, end - start) == (0, timedelta(days=1)) and start.day == 17


async def test_usage_counts_only_today_and_reports_time_to_reset(bus):
    await add_run(bus, tokens=300); await add_run(bus, tokens=200, status="failed")
    await add_run(bus, created=NOW - timedelta(days=1), tokens=9999)          # yesterday: not counted
    await add_run(bus, created=NOW.replace(hour=0, minute=0, second=0), tokens=50)   # exactly midnight: today
    u = await usage(bus)
    assert (u.orders_today, u.tokens_used, u.day) == (3, 550, "2026-12-17")
    assert u.resets_in_seconds == 8 * 3600 + 30 * 60


async def test_the_order_limit_refuses_at_the_limit_not_one_after(bus):
    for _ in range(2):
        await add_run(bus)
    assert (await usage(bus)).refusal() is None                 # 2 of 3: allowed
    await add_run(bus)
    msg = (await usage(bus)).refusal()
    assert msg and "Daily order limit reached (3 of 3)" in msg and "resets at 00:00 UTC (in 8 h 30 min)" in msg


async def test_the_token_budget_refuses_when_used_up(bus):
    await add_run(bus, tokens=999)
    assert (await usage(bus)).refusal() is None
    await add_run(bus, tokens=1)
    msg = (await usage(bus)).refusal()
    assert msg and "token budget used up (1,000 of 1,000)" in msg


async def test_yesterdays_usage_does_not_block_today(bus):
    for _ in range(5):
        await add_run(bus, created=NOW - timedelta(days=1), tokens=5000)
    assert (await usage(bus)).refusal() is None


# ---------- queue position ----------
async def run_obj(bus, rid):
    async with bus.sessions() as s:
        return await s.get(Run, rid)


async def test_queue_position_counts_running_and_earlier_waiting_orders(bus):
    await add_run(bus, status="running", created=NOW - timedelta(minutes=9))
    first = await add_run(bus, status="queued", created=NOW - timedelta(minutes=5))
    second = await add_run(bus, status="queued", created=NOW - timedelta(minutes=3))
    third = await add_run(bus, status="queued", created=NOW - timedelta(minutes=1))
    got = [await queue_ahead(bus.sessions, await run_obj(bus, r), 1) for r in (first, second, third)]
    assert got == [1, 2, 3]                    # one running, then FIFO


async def test_a_second_slot_means_one_fewer_order_ahead(bus):
    await add_run(bus, status="running", created=NOW - timedelta(minutes=9))
    queued = await add_run(bus, status="queued", created=NOW - timedelta(minutes=1))
    assert await queue_ahead(bus.sessions, await run_obj(bus, queued), 2) == 0        # a slot is free: starting now
    assert await queue_ahead(bus.sessions, await run_obj(bus, queued), 1) == 1


async def test_approvals_hold_a_slot_but_paused_runs_do_not(bus):
    await add_run(bus, status="awaiting_approval", created=NOW - timedelta(minutes=9))       # finished its job, waiting for a human
    await add_run(bus, status="approved", created=NOW - timedelta(minutes=8))                # resume job pending
    queued = await add_run(bus, status="queued", created=NOW - timedelta(minutes=1))
    assert await queue_ahead(bus.sessions, await run_obj(bus, queued), 1) == 1


async def test_only_queued_runs_have_anything_ahead(bus):
    r = await add_run(bus, status="running")
    assert await queue_ahead(bus.sessions, await run_obj(bus, r), 1) == 0


# ---------- the API ----------
class FakeQueue:
    def __init__(self):
        self.jobs = []

    async def enqueue_job(self, *a, **kw):
        self.jobs.append((a, kw))


@pytest.fixture
async def client(bus, monkeypatch):
    app = FastAPI()
    app.include_router(runs_api.router)

    async def docs():
        return []
    app.state.deps = NS(sessions=bus.sessions, packs={"p": object()}, kb=NS(list_documents=docs), bus=bus)
    app.state.queue = FakeQueue()
    monkeypatch.setattr(settings, "daily_order_limit", 2)
    monkeypatch.setattr(settings, "daily_token_budget", 1000)
    monkeypatch.setattr(settings, "max_concurrent_runs", 1)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t"), app


ORDER = {"pack_id": "p", "question": "hello there?"}


async def test_an_order_over_the_daily_limit_is_refused_with_a_reason_and_retry_after(client, bus):
    c, app = client
    async with c:
        for _ in range(2):
            assert (await c.post("/runs", json=ORDER)).status_code == 200
        r = await c.post("/runs", json=ORDER)
    assert r.status_code == 429 and "Daily order limit reached (2 of 2)" in r.json()["detail"] and int(r.headers["retry-after"]) > 0
    assert len(app.state.queue.jobs) == 2                       # the refused order was never queued


async def test_an_order_is_refused_once_the_token_budget_is_spent(client, bus):
    c, _ = client
    await add_run(bus, created=datetime.now(UTC), tokens=1000)
    async with c:
        r = await c.post("/runs", json=ORDER)
    assert r.status_code == 429 and "token budget used up" in r.json()["detail"]


async def test_usage_endpoint_reports_allowance_queue_and_refusal(client, bus):
    c, _ = client
    await add_run(bus, created=datetime.now(UTC), tokens=400)
    await add_run(bus, status="running", created=datetime.now(UTC))
    await add_run(bus, status="queued", created=datetime.now(UTC))
    async with c:
        u = (await c.get("/usage")).json()
    assert (u["tokens_used"], u["token_budget"], u["orders_today"], u["order_limit"]) == (400, 1000, 3, 2)
    assert (u["running"], u["queued"], u["max_concurrent"]) == (1, 1, 1) and "Daily order limit" in u["refusal"]


async def test_run_status_tells_a_waiting_order_how_many_are_ahead(client, bus):
    c, _ = client
    await add_run(bus, status="running", created=datetime.now(UTC) - timedelta(minutes=5))
    rid = await add_run(bus, status="queued", created=datetime.now(UTC))
    async with c:
        body = (await c.get(f"/runs/{rid}")).json()
    assert body["status"] == "queued" and body["ahead"] == 1


# ---------- orphans ----------
async def test_orders_left_running_by_a_dead_worker_are_failed_visibly_at_startup(bus):
    from app.engine.runs import ORPHAN_MESSAGE, fail_orphans
    from app.events.schema import EventType as T
    ghost = await add_run(bus, status="running")
    waiting = await add_run(bus, status="queued")
    paused = await add_run(bus, status="awaiting_approval")
    done = await add_run(bus, status="served")
    got = await fail_orphans(NS(sessions=bus.sessions, bus=bus))
    assert got == [ghost]
    assert (await run_obj(bus, ghost)).status == "failed" and (await run_obj(bus, ghost)).result == {"error": ORPHAN_MESSAGE}
    events = await bus.list_after(ghost)
    assert [e.type for e in events] == [T.RUN_FAILED] and "restarted" in events[0].payload["message"]
    for rid, status in ((waiting, "queued"), (paused, "awaiting_approval"), (done, "served")):
        assert (await run_obj(bus, rid)).status == status                  # nothing else is touched
    assert await queue_ahead(bus.sessions, await run_obj(bus, waiting), 1) == 0   # the ghost no longer holds a place

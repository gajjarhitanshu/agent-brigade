import uuid

from arq.connections import RedisSettings

from app.config import settings
from app.deps import build_deps
from app.engine.gate import RunGate
from app.engine.runner import resume_order, run_order
from app.engine.runs import fail_orphans


async def startup(ctx):
    ctx["deps"], ctx["close"] = await build_deps()
    ctx["gate"] = RunGate(settings.max_concurrent_runs)
    await fail_orphans(ctx["deps"])      # a crash must not leave a ghost order holding a place in the queue


async def shutdown(ctx):
    await ctx["close"]()


async def run_order_job(ctx, run_id: str):
    async with ctx["gate"]:        # wait in line; the run's status stays 'queued' until it is its turn
        await run_order(ctx["deps"], uuid.UUID(run_id))


async def resume_order_job(ctx, run_id: str):
    await resume_order(ctx["deps"], uuid.UUID(run_id))


class WorkerSettings:
    functions = [run_order_job, resume_order_job]  # noqa: RUF012
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    job_timeout = 6 * 3600   # includes time waiting in line behind slow local-model orders
    max_jobs = settings.max_concurrent_runs + 8   # waiting orders and quick approval jobs must not be starved by running ones

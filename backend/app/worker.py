import uuid

from arq.connections import RedisSettings

from app.config import settings
from app.deps import build_deps
from app.engine.runner import resume_order, run_order


async def startup(ctx):
    ctx["deps"], ctx["close"] = await build_deps()


async def shutdown(ctx):
    await ctx["close"]()


async def run_order_job(ctx, run_id: str):
    await run_order(ctx["deps"], uuid.UUID(run_id))


async def resume_order_job(ctx, run_id: str):
    await resume_order(ctx["deps"], uuid.UUID(run_id))


class WorkerSettings:
    functions = [run_order_job, resume_order_job]  # noqa: RUF012
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    job_timeout = 1800  # local models are slow
    max_jobs = 3

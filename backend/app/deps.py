import os

"""Builds the engine's shared dependencies. Used by the API process and the worker."""
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from redis.asyncio import Redis

from app.config import ROOT, settings
from app.db.session import make_sessions
from app.engine.state import Deps
from app.events.bus import EventBus
from app.knowledge.service import KnowledgeBase
from app.llm.adapter import LLM
from app.llm.config import load_models_config
from app.packs.loader import PACKS_DIR, load_all
from app.tools import default_registry
from app.tracing import setup_tracing


async def build_deps():
    models = load_models_config()  # also loads .env into os.environ
    setup_tracing()
    engine, sessions = make_sessions(settings.database_url)
    redis = Redis.from_url(settings.redis_url)
    llm = LLM(models)
    pg_url = settings.database_url.replace("postgresql+psycopg://", "postgresql://")
    pool = AsyncConnectionPool(pg_url, max_size=5, open=False,
                               kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row})
    await pool.open()
    checkpointer = AsyncPostgresSaver(pool)
    await checkpointer.setup()
    kb = KnowledgeBase(sessions, llm, ROOT / "uploads")
    deps = Deps(sessions=sessions, bus=EventBus(sessions, redis), llm=llm, registry=default_registry(), kb=kb,
                packs=load_all(models), models=models, templates_dir=PACKS_DIR / "templates", checkpointer=checkpointer,
                debug_force_bad_answer=os.environ.get("ENGINE_DEBUG_FORCE_BAD_ANSWER") == "1")

    async def close():
        await pool.close()
        await redis.aclose()
        await engine.dispose()

    return deps, close

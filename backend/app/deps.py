"""Builds the engine's shared dependencies. Used by the API process and the worker."""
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


async def build_deps():
    models = load_models_config()
    engine, sessions = make_sessions(settings.database_url)
    redis = Redis.from_url(settings.redis_url)
    llm = LLM(models)
    kb = KnowledgeBase(sessions, llm, ROOT / "uploads")
    deps = Deps(sessions=sessions, bus=EventBus(sessions, redis), llm=llm, registry=default_registry(), kb=kb,
                packs=load_all(models), models=models, templates_dir=PACKS_DIR / "templates")

    async def close():
        await redis.aclose()
        await engine.dispose()

    return deps, close

from contextlib import asynccontextmanager

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import create_engine, text

from app.api import documents, events, runs
from app.config import settings
from app.deps import build_deps


@asynccontextmanager
async def lifespan(app: FastAPI):
    deps, close = await build_deps()
    app.state.deps, app.state.bus, app.state.kb = deps, deps.bus, deps.kb
    app.state.queue = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    yield
    await app.state.queue.aclose()
    await close()


app = FastAPI(title="Restaurant Agents", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[settings.web_origin], allow_methods=["*"], allow_headers=["*"])
app.include_router(events.router)
app.include_router(documents.router)
app.include_router(runs.router)


@app.get("/health")
def health():
    with create_engine(settings.database_url).connect() as conn:
        conn.execute(text("select 1"))
    return {"status": "ok"}

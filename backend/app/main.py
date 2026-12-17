from contextlib import asynccontextmanager

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import create_engine, text

from app.api import auth as auth_api
from app.api import documents, events, runs
from app.auth import require_owner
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


# Private app: no public API docs/schema. Every router except /health and /auth/* requires the owner session.
app = FastAPI(title="Restaurant Agents", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(CORSMiddleware, allow_origins=[settings.web_origin], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])
owner = [Depends(require_owner)]
app.include_router(auth_api.router)
app.include_router(events.router, dependencies=owner)
app.include_router(documents.router, dependencies=owner)
app.include_router(runs.router, dependencies=owner)


@app.get("/health")
def health():
    with create_engine(settings.database_url).connect() as conn:
        conn.execute(text("select 1"))
    return {"status": "ok"}

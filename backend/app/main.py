from contextlib import asynccontextmanager

from fastapi import FastAPI
from redis.asyncio import Redis
from sqlalchemy import create_engine, text

from app.api import events
from app.config import settings
from app.db.session import make_sessions
from app.events.bus import EventBus


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine, sessions = make_sessions(settings.database_url)
    redis = Redis.from_url(settings.redis_url)
    app.state.bus = EventBus(sessions, redis)
    yield
    await redis.aclose()
    await engine.dispose()


app = FastAPI(title="Restaurant Agents", lifespan=lifespan)
app.include_router(events.router)


@app.get("/health")
def health():
    with create_engine(settings.database_url).connect() as conn:
        conn.execute(text("select 1"))
    return {"status": "ok"}

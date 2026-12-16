import uuid

import fakeredis
import psycopg
import pytest
import pytest_asyncio
from sqlalchemy import create_engine, text

from app.config import settings
from app.db.models import Base, Run
from app.db.session import make_sessions
from app.events.bus import EventBus

TEST_DB = "agents_test"
ADMIN_URL = settings.database_url.replace("postgresql+psycopg://", "postgresql://").rsplit("/", 1)[0] + "/postgres"
TEST_URL = settings.database_url.rsplit("/", 1)[0] + f"/{TEST_DB}"


@pytest.fixture(scope="session", autouse=True)
def test_database():
    with psycopg.connect(ADMIN_URL, autocommit=True) as c:
        if not c.execute("select 1 from pg_database where datname=%s", (TEST_DB,)).fetchone():
            c.execute(f"create database {TEST_DB}")
    eng = create_engine(TEST_URL)
    with eng.begin() as conn:
        conn.execute(text("create extension if not exists vector"))
    Base.metadata.create_all(eng)
    yield
    eng.dispose()


@pytest_asyncio.fixture
async def bus(test_database):
    engine, sessions = make_sessions(TEST_URL)
    redis = fakeredis.FakeAsyncRedis()
    async with sessions() as s, s.begin():
        await s.execute(text("truncate runs, documents cascade"))
    yield EventBus(sessions, redis)
    await redis.aclose()
    await engine.dispose()


@pytest_asyncio.fixture
async def run_id(bus):
    rid = uuid.uuid4()
    async with bus.sessions() as s, s.begin():
        s.add(Run(id=rid, pack_id="demo", question="q"))
    return rid

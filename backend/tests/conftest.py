import uuid
from pathlib import Path

import fakeredis
import psycopg
import pytest
import pytest_asyncio
from sqlalchemy import create_engine, text

from app.config import settings
from app.db.models import Base, Run
from app.db.session import make_sessions
from app.events.bus import EventBus

TEST_MODELS = Path(__file__).parent / "models_fallback.yaml"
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
    Base.metadata.drop_all(eng)      # rebuild from the models each session so a new column never hides behind an old test DB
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


def fake_embed_backend():
    """Deterministic bag-of-words embedding: texts sharing words are close. Counts calls."""
    import hashlib
    import math
    import re
    from types import SimpleNamespace as NS

    calls = []

    async def embed(model, input, api_base=None):
        calls.append(list(input))
        out = []
        for t in input:
            v = [0.0] * 768
            for w in re.findall(r"[a-z0-9]+", t.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 768] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append({"embedding": [x / n for x in v]})
        return NS(data=out)

    embed.calls = calls
    return embed


@pytest_asyncio.fixture
async def kb(bus, tmp_path):
    from app.knowledge.service import KnowledgeBase
    from app.llm.adapter import LLM
    from app.llm.config import load_models_config

    cfg = load_models_config(env={"GEMINI_MODEL": "g", "LOCAL_CHAT_MODEL": "l", "LOCAL_EMBED_MODEL": "e"})
    backend = fake_embed_backend()
    k = KnowledgeBase(bus.sessions, LLM(cfg, embed_backend=backend), tmp_path / "uploads")
    k.embed_calls = backend.calls
    return k

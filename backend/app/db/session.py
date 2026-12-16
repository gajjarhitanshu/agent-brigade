from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


def make_sessions(url: str):
    engine = create_async_engine(url)
    return engine, async_sessionmaker(engine, expire_on_commit=False)

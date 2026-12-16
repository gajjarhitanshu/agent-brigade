from fastapi import FastAPI
from sqlalchemy import create_engine, text

from app.config import settings

app = FastAPI(title="Restaurant Agents")


@app.get("/health")
def health():
    with create_engine(settings.database_url).connect() as conn:
        conn.execute(text("select 1"))
    return {"status": "ok"}

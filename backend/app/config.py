from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://agents:agents@localhost:5432/agents"
    redis_url: str = "redis://localhost:6379/0"
    web_origin: str = "http://localhost:3000"
    owner_password_hash: str = ""   # set with: uv run python -m app.auth set-password
    session_secret: str = ""
    cookie_secure: bool = False     # True when served over HTTPS
    max_concurrent_runs: int = 1    # orders running at once; the rest wait in line (one local-model order already uses most of a 16 GB Mac)
    daily_token_budget: int = 2_000_000
    daily_order_limit: int = 50


settings = Settings()

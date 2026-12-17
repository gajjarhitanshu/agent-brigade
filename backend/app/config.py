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


settings = Settings()

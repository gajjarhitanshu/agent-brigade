import os
import re
from pathlib import Path

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel

from app.config import ROOT

DEFAULT_PATH = ROOT / "config" / "models.yaml"


class RoleConfig(BaseModel):
    model: str
    fallback: str | None = None
    max_output_tokens: int = 2000
    retries: int = 1  # extra attempts on the same model after a transient error (e.g. Ollama repeat-limit abort)
    think: bool | None = None  # False = disable Qwen-style thinking on Ollama models (much faster)
    num_ctx: int | None = None  # context window for Ollama models (their default is small)
    price_per_1m_tokens: float = 0.0  # free tier / local = 0


class Limits(BaseModel):
    max_waiters_hard_cap: int = 7
    max_review_retries: int = 2
    run_token_cap: int = 300_000


class ModelsConfig(BaseModel):
    roles: dict[str, RoleConfig]
    embeddings: dict[str, str]
    limits: Limits = Limits()


def _expand(text: str, env: dict[str, str]) -> str:
    def sub(m: re.Match) -> str:
        if m.group(1) not in env:
            raise ValueError(f"models.yaml needs env var {m.group(1)}")
        return env[m.group(1)]
    return re.sub(r"\$\{(\w+)\}", sub, text)


def load_models_config(path: Path = DEFAULT_PATH, env: dict[str, str] | None = None) -> ModelsConfig:
    if env is None:
        load_dotenv(ROOT / ".env")
        env = dict(os.environ)
    return ModelsConfig.model_validate(yaml.safe_load(_expand(Path(path).read_text(), env)))

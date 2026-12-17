"""Phase 3 privacy decision: everything stays on this machine."""
import re

from app.config import ROOT
from app.llm.config import load_models_config

ENV = {"LOCAL_CHAT_MODEL": "ollama_chat/qwen3:8b", "LOCAL_EMBED_MODEL": "nomic-embed-text"}


def test_shipped_config_needs_no_hosted_model_variable():
    load_models_config(env=ENV)  # would raise if models.yaml still required GEMINI_MODEL


def test_every_configured_model_is_a_local_ollama_model_with_no_hosted_fallback():
    cfg = load_models_config(env=ENV)
    for name, role in cfg.roles.items():
        assert role.model.startswith("ollama"), name
        assert role.fallback is None, name


def test_no_hosted_provider_is_mentioned_in_the_shipped_config():
    text = (ROOT / "config" / "models.yaml").read_text().lower()
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert not re.search(r"gemini|openai|anthropic|vertex|azure|bedrock", code)


def test_cloud_tracing_is_off_in_the_example_env():
    ex = (ROOT / ".env.example").read_text()
    assert not re.search(r"^ALLOW_CLOUD_TRACING=", ex, re.MULTILINE)      # only ever mentioned in a comment
    assert not re.search(r"^LANGFUSE_(PUBLIC|SECRET)_KEY=.+", ex, re.MULTILINE)

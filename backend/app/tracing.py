"""Optional Langfuse tracing via LiteLLM callbacks. The engine runs identically without it."""
import logging
import os

log = logging.getLogger(__name__)


def tracing_enabled(env=os.environ) -> bool:
    return bool(env.get("LANGFUSE_PUBLIC_KEY") and env.get("LANGFUSE_SECRET_KEY"))


def setup_tracing(env=os.environ) -> bool:
    """Turn on Langfuse if both keys are set. Returns whether it is on. Never raises."""
    if not tracing_enabled(env):
        log.info("tracing disabled (no Langfuse keys)")
        return False
    try:
        import langfuse  # noqa: F401
        import litellm
    except ImportError:
        log.warning("Langfuse keys are set but the 'langfuse' package is not installed "
                    "(uv sync --extra tracing); tracing disabled")
        return False
    for attr in ("success_callback", "failure_callback"):
        cbs = list(getattr(litellm, attr, []) or [])
        if "langfuse" not in cbs:
            setattr(litellm, attr, [*cbs, "langfuse"])
    log.info("Langfuse tracing enabled")
    return True

"""Optional Langfuse tracing via LiteLLM callbacks. The engine runs identically without it."""
import logging
import os

log = logging.getLogger(__name__)


def tracing_enabled(env=os.environ) -> bool:
    """Cloud tracing sends prompts and answers (so document text) to a third party. It is OFF unless the keys are set
    AND ALLOW_CLOUD_TRACING=1 says the owner accepts that."""
    return bool(env.get("LANGFUSE_PUBLIC_KEY") and env.get("LANGFUSE_SECRET_KEY") and env.get("ALLOW_CLOUD_TRACING") == "1")


def setup_tracing(env=os.environ) -> bool:
    """Turn on Langfuse if both keys are set. Returns whether it is on. Never raises."""
    if not tracing_enabled(env):
        if env.get("LANGFUSE_PUBLIC_KEY") and env.get("LANGFUSE_SECRET_KEY"):
            log.warning("Langfuse keys are set but tracing stays OFF: it would send document text to a third party. "
                        "Set ALLOW_CLOUD_TRACING=1 to allow it.")
        else:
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

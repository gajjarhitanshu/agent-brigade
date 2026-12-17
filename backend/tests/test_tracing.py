import sys

from app.tracing import setup_tracing, tracing_enabled


def test_disabled_without_keys():
    assert not tracing_enabled({}) and not tracing_enabled({"LANGFUSE_PUBLIC_KEY": "pk"})
    assert setup_tracing({"LANGFUSE_PUBLIC_KEY": "", "LANGFUSE_SECRET_KEY": ""}) is False


def test_keys_set_but_package_missing_does_not_raise(monkeypatch):
    monkeypatch.setitem(sys.modules, "langfuse", None)  # makes `import langfuse` raise ImportError
    assert setup_tracing({"LANGFUSE_PUBLIC_KEY": "pk", "LANGFUSE_SECRET_KEY": "sk", "ALLOW_CLOUD_TRACING": "1"}) is False


def test_keys_alone_do_not_turn_on_cloud_tracing(caplog):
    """Local-only mode: Langfuse Cloud would receive document text, so keys are not enough."""
    keys = {"LANGFUSE_PUBLIC_KEY": "pk", "LANGFUSE_SECRET_KEY": "sk"}
    assert tracing_enabled(keys) is False
    with caplog.at_level("WARNING"):
        assert setup_tracing(keys) is False
    assert "stays OFF" in caplog.text
    assert tracing_enabled({**keys, "ALLOW_CLOUD_TRACING": "1"}) is True

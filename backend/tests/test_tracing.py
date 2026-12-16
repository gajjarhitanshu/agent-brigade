import sys

from app.tracing import setup_tracing, tracing_enabled


def test_disabled_without_keys():
    assert not tracing_enabled({}) and not tracing_enabled({"LANGFUSE_PUBLIC_KEY": "pk"})
    assert setup_tracing({"LANGFUSE_PUBLIC_KEY": "", "LANGFUSE_SECRET_KEY": ""}) is False


def test_keys_set_but_package_missing_does_not_raise(monkeypatch):
    monkeypatch.setitem(sys.modules, "langfuse", None)  # makes `import langfuse` raise ImportError
    assert setup_tracing({"LANGFUSE_PUBLIC_KEY": "pk", "LANGFUSE_SECRET_KEY": "sk"}) is False

from types import SimpleNamespace as NS

import pytest

from app.llm.adapter import LLM, BudgetExceeded, Ledger
from app.llm.config import load_models_config
from tests.conftest import TEST_MODELS

ENV = {"GEMINI_MODEL": "gemini/x", "LOCAL_CHAT_MODEL": "ollama_chat/q", "LOCAL_EMBED_MODEL": "emb"}


def resp(text="hi", p=10, c=5, tool=None):
    tc = [NS(id="1", function=NS(name=tool[0], arguments=tool[1]))] if tool else None
    return NS(choices=[NS(message=NS(content=text, tool_calls=tc))], usage=NS(prompt_tokens=p, completion_tokens=c))


class FakeBackend:
    def __init__(self, fail=(), reply=None):
        self.calls, self.fail, self.reply = [], set(fail), reply or resp()

    async def __call__(self, model, **kw):
        self.calls.append((model, kw))
        if model in self.fail:
            raise RuntimeError("401 invalid key")
        return self.reply


def make(backend):
    return LLM(load_models_config(TEST_MODELS, env=ENV), backend=backend)


def test_config_expands_env():
    cfg = load_models_config(TEST_MODELS, env=ENV)
    assert cfg.roles["manager"].model == "gemini/x" and cfg.roles["manager"].fallback == "ollama_chat/q"
    assert cfg.roles["waiter"].model == "ollama_chat/q" and cfg.limits.run_token_cap == 300000


def test_config_missing_env_var():
    with pytest.raises(ValueError, match="GEMINI_MODEL"):
        load_models_config(TEST_MODELS, env={})


async def test_role_maps_to_model():
    b = FakeBackend()
    r = await make(b).complete("waiter", [{"role": "user", "content": "x"}])
    assert b.calls[0][0] == "ollama_chat/q" and not r.fell_back
    assert b.calls[0][1]["max_tokens"] == 2000


async def test_manager_falls_back_on_error():
    b = FakeBackend(fail={"gemini/x"})
    r = await make(b).complete("manager", [{"role": "user", "content": "x"}])
    assert [c[0] for c in b.calls] == ["gemini/x", "ollama_chat/q"]
    assert r.fell_back and r.model == "ollama_chat/q"
    assert "401 invalid key" in r.fallback_reason


class FlakyBackend(FakeBackend):
    """Fails the first call for a model with a transient error, then works."""
    def __init__(self, error, **kw):
        super().__init__(**kw)
        self.error, self.failed = error, set()

    async def __call__(self, model, **kw):
        if model not in self.failed:
            self.failed.add(model)
            self.calls.append((model, kw))
            raise RuntimeError(self.error)
        return await super().__call__(model, **kw)


async def test_transient_error_is_retried_on_the_same_model_with_a_different_sampler():
    b = FlakyBackend('{"error":"prediction aborted, token repeat limit reached"}')
    r = await make(b).complete("waiter", [{"role": "user", "content": "x"}])
    assert not r.fell_back and r.model == "ollama_chat/q" and len(b.calls) == 2
    assert "temperature" not in b.calls[0][1] and b.calls[1][1]["temperature"] > 0.3 and b.calls[1][1]["repeat_penalty"] > 1


async def test_a_bad_key_is_not_retried_but_goes_straight_to_the_fallback():
    b = FakeBackend(fail={"gemini/x"})
    r = await make(b).complete("manager", [{"role": "user", "content": "x"}])
    assert [c[0] for c in b.calls] == ["gemini/x", "ollama_chat/q"] and r.fell_back


async def test_retry_can_be_switched_off_and_a_second_failure_still_surfaces():
    cfg = load_models_config(TEST_MODELS, env=ENV)
    cfg.roles["waiter"].retries = 0
    b = FlakyBackend("token repeat limit reached")
    with pytest.raises(RuntimeError, match="all models failed"):
        await LLM(cfg, backend=b).complete("waiter", [])
    assert len(b.calls) == 1

    class AlwaysBroken(FakeBackend):
        async def __call__(self, model, **kw):
            self.calls.append((model, kw))
            raise RuntimeError("connection reset")
    b2 = AlwaysBroken()
    with pytest.raises(RuntimeError, match="all models failed"):
        await make(b2).complete("waiter", [])
    assert len(b2.calls) == 2                                   # one retry, then give up


async def test_ollama_models_are_called_at_the_configured_address(monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://gpu-box.lan:11434/")
    b = FakeBackend()
    await make(b).complete("waiter", [{"role": "user", "content": "x"}])
    assert b.calls[0][1]["api_base"] == "http://gpu-box.lan:11434"            # trailing slash tidied
    seen = {}

    async def emb(model, input, api_base):
        seen["base"] = api_base
        return NS(data=[{"embedding": [0.0]} for _ in input])
    await LLM(load_models_config(TEST_MODELS, env=ENV), embed_backend=emb).embed(["a"])
    assert seen["base"] == "http://gpu-box.lan:11434"


async def test_waiter_has_no_fallback_so_error_raises():
    with pytest.raises(RuntimeError, match="all models failed"):
        await make(FakeBackend(fail={"ollama_chat/q"})).complete("waiter", [])


async def test_think_stripped_and_tool_calls_parsed():
    b = FakeBackend(reply=resp("<think>hmm</think>answer", tool=("add", '{"a":2,"b":3}')))
    r = await make(b).complete("waiter", [], tools=[{"type": "function"}])
    assert r.content == "answer" and r.tool_calls[0]["name"] == "add"
    assert "tools" in b.calls[0][1]


async def test_token_accounting_per_agent():
    llm, led = make(FakeBackend()), Ledger()
    await llm.complete("waiter", [], ledger=led, agent_id="waiter-1")
    await llm.complete("waiter", [], ledger=led, agent_id="waiter-1")
    await llm.complete("waiter", [], ledger=led, agent_id="waiter-2")
    assert led.by_agent["waiter-1"].total == 30 and led.total == 45


async def test_usage_estimated_when_missing():
    r = NS(choices=[NS(message=NS(content="x" * 40, tool_calls=None))], usage=None)
    out = await make(FakeBackend(reply=r)).complete("waiter", [{"role": "user", "content": "y" * 80}])
    assert out.usage.prompt == 20 and out.usage.completion == 10


async def test_agent_budget_enforced():
    llm, led = make(FakeBackend()), Ledger()
    await llm.complete("waiter", [], ledger=led, agent_id="w", token_budget=20)
    await llm.complete("waiter", [], ledger=led, agent_id="w", token_budget=20)
    with pytest.raises(BudgetExceeded):
        await llm.complete("waiter", [], ledger=led, agent_id="w", token_budget=20)


async def test_run_cap_enforced():
    llm = make(FakeBackend(reply=resp(p=200_000, c=100_000)))
    led = Ledger()
    await llm.complete("waiter", [], ledger=led)
    with pytest.raises(BudgetExceeded, match="run token cap"):
        await llm.complete("waiter", [], ledger=led)


async def test_embed():
    async def emb(model, input, api_base=None):
        assert model == "ollama/emb"
        return NS(data=[{"embedding": [0.1, 0.2]} for _ in input])
    llm = LLM(load_models_config(TEST_MODELS, env=ENV), embed_backend=emb)
    assert await llm.embed(["a", "b"]) == [[0.1, 0.2], [0.1, 0.2]]

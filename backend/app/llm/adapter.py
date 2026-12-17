"""LLM adapter: role -> model, fallback, token accounting. The backend is injectable (fake in tests)."""
import os
import re
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.llm.config import ModelsConfig

Backend = Callable[..., Awaitable[Any]]
THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


class BudgetExceeded(Exception):
    pass


@dataclass
class Usage:
    prompt: int = 0
    completion: int = 0

    @property
    def total(self) -> int:
        return self.prompt + self.completion


@dataclass
class LLMResult:
    content: str
    tool_calls: list[dict]
    usage: Usage
    model: str
    fell_back: bool = False
    fallback_reason: str | None = None  # why the primary model was skipped (e.g. 429 quota)


@dataclass
class Ledger:
    """Token usage for one run, per agent and in total."""
    by_agent: dict[str, Usage] = field(default_factory=lambda: defaultdict(Usage))
    by_model: dict[str, int] = field(default_factory=lambda: defaultdict(int))

    def add(self, agent_id: str, model: str, u: Usage) -> None:
        a = self.by_agent[agent_id]
        a.prompt += u.prompt
        a.completion += u.completion
        self.by_model[model] += u.total

    @property
    def total(self) -> int:
        return sum(u.total for u in self.by_agent.values())


def ollama_base() -> str:
    """Where Ollama listens (OLLAMA_BASE_URL in .env, which load_models_config puts in the environment)."""
    return os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")


def _default_backend() -> Backend:
    import litellm
    litellm.suppress_debug_info = True  # no 'Give Feedback' banners on every handled provider error
    return litellm.acompletion


def _default_embed_backend() -> Backend:
    import litellm
    return litellm.aembedding


TRANSIENT = ("repeat limit", "aborted", "timed out", "timeout", "connection", "internal server error", "500", "502", "503", "overloaded")


def _transient(e: Exception) -> bool:
    return any(k in f"{type(e).__name__} {e}".lower() for k in TRANSIENT)


def _short(e: Exception) -> str:
    msg = " ".join(str(e).split())
    return msg[:160] + ("…" if len(msg) > 160 else "")


def _estimate(text: str) -> int:
    return max(1, len(text) // 4)


class LLM:
    def __init__(self, config: ModelsConfig, backend: Backend | None = None,
                 embed_backend: Backend | None = None):
        self.config = config
        self._backend = backend
        self._embed_backend = embed_backend

    async def complete(self, role: str, messages: list[dict], *, ledger: Ledger | None = None,
                       agent_id: str | None = None, token_budget: int | None = None,
                       tools: list[dict] | None = None, json_mode: bool = False,
                       trace_id: str | None = None) -> LLMResult:
        rc = self.config.roles[role]
        agent = agent_id or role
        if ledger is not None:
            if ledger.total >= self.config.limits.run_token_cap:
                raise BudgetExceeded("run token cap reached")
            if token_budget is not None and ledger.by_agent[agent].total >= token_budget:
                raise BudgetExceeded(f"{agent} exceeded its token budget of {token_budget}")
        backend = self._backend or _default_backend()
        kwargs: dict[str, Any] = {"messages": messages, "max_tokens": rc.max_output_tokens}
        if tools:
            kwargs["tools"] = tools
        if trace_id:
            kwargs["metadata"] = {"trace_id": trace_id, "generation_name": agent_id or role}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        models = [rc.model] + ([rc.fallback] if rc.fallback else [])
        last_err: Exception | None = None
        for i, model in enumerate(models):
            resp = None
            for attempt in range(1 + max(0, rc.retries)):
                extra: dict[str, Any] = {}
                if model.startswith("ollama"):
                    extra["api_base"] = ollama_base()
                    if rc.num_ctx:
                        extra["num_ctx"] = rc.num_ctx
                    if rc.think is not None:
                        extra["think"] = rc.think
                    if attempt:  # a different sampler path breaks a degenerate repetition loop
                        extra.update(temperature=0.4 + 0.2 * attempt, repeat_penalty=1.15)
                try:
                    resp = await backend(model=model, **kwargs, **extra)
                    break
                except Exception as e:  # noqa: BLE001 - provider error / bad key / rate limit
                    last_err = e
                    if not _transient(e):
                        break          # a bad key or quota will not fix itself: go straight to the fallback
            if resp is None:
                continue
            result = self._parse(resp, model, messages, fell_back=i > 0)
            if i > 0 and last_err is not None:
                result.fallback_reason = _short(last_err)
            if ledger is not None:
                ledger.add(agent, model, result.usage)
            return result
        raise RuntimeError(f"all models failed for role '{role}': {last_err}") from last_err

    @staticmethod
    def _parse(resp: Any, model: str, messages: list[dict], fell_back: bool) -> LLMResult:
        msg = resp.choices[0].message
        content = THINK.sub("", msg.content or "").strip()
        calls = [{"id": getattr(t, "id", None), "name": t.function.name, "arguments": t.function.arguments}
                 for t in (getattr(msg, "tool_calls", None) or [])]
        u = getattr(resp, "usage", None)
        if u and getattr(u, "prompt_tokens", None) is not None:
            usage = Usage(u.prompt_tokens, u.completion_tokens or 0)
        else:  # provider gave no usage: estimate
            usage = Usage(_estimate(" ".join(str(m.get("content", "")) for m in messages)), _estimate(content))
        return LLMResult(content, calls, usage, model, fell_back)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        backend = self._embed_backend or _default_embed_backend()
        model = self.config.embeddings["model"]
        resp = await backend(model=f"ollama/{model}", input=texts, api_base=ollama_base())
        return [d["embedding"] for d in resp.data]

    def cost(self, role: str, tokens: int) -> float:
        return tokens / 1_000_000 * self.config.roles[role].price_per_1m_tokens

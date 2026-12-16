import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, TypedDict

from app.events.bus import EventBus
from app.events.schema import EventType
from app.knowledge.service import KnowledgeBase
from app.llm.adapter import LLM, Ledger
from app.llm.config import ModelsConfig
from app.packs.schema import Pack
from app.tools.registry import ToolContext, ToolRegistry
from app.tracing import tracing_enabled

CHUNK_TAG = re.compile(r"\[chunk:\s*([^\]]*?)\s*\]", re.IGNORECASE)


def cited_ids(text: str) -> list[str]:
    """Ids inside [chunk:...] tags, lowercased, de-duplicated, in order."""
    return list(dict.fromkeys(m.lower() for m in CHUNK_TAG.findall(text)))


def merge(a: dict, b: dict) -> dict:
    return {**a, **b}


def merge_deleting(a: dict, b: dict) -> dict:
    """Merge; a None value deletes the key (used to reset tasks for a retry)."""
    out = {**a}
    for k, v in b.items():
        if v is None:
            out.pop(k, None)
        else:
            out[k] = v
    return out


def add_spend(a: dict, b: dict) -> dict:
    """agent_id -> {prompt, completion, ms}; numbers accumulate across attempts."""
    out = {k: dict(v) for k, v in a.items()}
    for k, v in b.items():
        cur = out.setdefault(k, {"prompt": 0, "completion": 0, "ms": 0})
        for f in cur:
            cur[f] += v.get(f, 0)
    return out


class RunState(TypedDict, total=False):
    question: str
    started_at: float
    plan: dict
    waiters: dict[str, str]            # role id -> agent id
    results: Annotated[dict, merge_deleting]   # task id -> {output, agent_id, role, attempt}
    retrieved: Annotated[dict, merge]  # chunk id -> {document, page, heading}
    spend: Annotated[dict, add_spend]
    ready: list[str]
    announced: list[str]               # tasks already reported as waiting
    feedback: dict[str, str]           # task id -> reviewer feedback for the retry
    previous: dict[str, str]           # task id -> rejected output
    retries: int
    review: dict
    flagged: bool
    final: dict
    approval_requested_at: float
    approval_wait_ms: int


@dataclass
class Deps:
    sessions: Any
    bus: EventBus
    llm: LLM
    registry: ToolRegistry
    kb: KnowledgeBase
    packs: dict[str, Pack]
    models: ModelsConfig
    templates_dir: Path
    checkpointer: Any = None           # LangGraph checkpointer (Postgres in prod, memory in tests)
    debug_force_bad_answer: bool = False  # dev only: corrupt the first final answer to exercise review


@dataclass
class RunCtx:
    deps: Deps
    run_id: uuid.UUID
    pack: Pack
    question: str
    docs: list[dict]                   # {id, name, stored}
    ledger: Ledger = field(default_factory=Ledger)

    @property
    def trace_id(self) -> str | None:
        return str(self.run_id) if tracing_enabled() else None

    @property
    def docs_text(self) -> str:
        return "\n".join(f"- {d['name']} (file: {d['stored']})" for d in self.docs) or "(none)"

    @property
    def tool_ctx(self) -> ToolContext:
        return ToolContext(upload_dir=self.deps.kb.upload_dir,
                           extras={"kb": self.deps.kb, "document_ids": [d["id"] for d in self.docs] or None})

    async def emit(self, type: EventType, agent_id: str | None = None, task_id: str | None = None, **payload):
        return await self.deps.bus.emit(self.run_id, type, agent_id=agent_id, task_id=task_id, payload=payload)

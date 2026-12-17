"""Manager: planning and review prompts, JSON parsing, plan validation."""
import json
import re
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

from app.llm.adapter import LLM, Ledger
from app.llm.config import Limits
from app.packs.schema import Pack

PROMPTS = Path(__file__).parent / "prompts"


class ManagerError(Exception):
    """The manager could not produce a valid plan or review. Message is readable."""


class TaskSpec(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]+$")
    role: str
    instruction: str = Field(min_length=1)
    depends_on: list[str] = []
    token_budget: int | None = Field(None, gt=0)


class Plan(BaseModel):
    summary: str = ""
    final_task: str | None = None
    tasks: list[TaskSpec] = Field(min_length=1)

    def task(self, task_id: str) -> TaskSpec:
        return next(t for t in self.tasks if t.id == task_id)

    def ancestors(self, task_id: str) -> set[str]:
        """The task itself plus everything it (transitively) depends on."""
        out, stack = set(), [task_id]
        while stack:
            t = stack.pop()
            if t not in out:
                out.add(t)
                stack += self.task(t).depends_on
        return out

    def dependents_closure(self, ids: set[str]) -> set[str]:
        """ids plus every task that (transitively) depends on them."""
        out = set(ids)
        grew = True
        while grew:
            grew = False
            for t in self.tasks:
                if t.id not in out and out & set(t.depends_on):
                    out.add(t.id)
                    grew = True
        return out


class Review(BaseModel):
    passed: bool
    failed_checks: list[str] = []
    reason: str = ""
    retry_tasks: list[str] = []


def render(name: str, **values: str) -> str:
    text = (PROMPTS / f"{name}.md").read_text()
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", str(v))
    return text


def extract_json(text: str) -> dict:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object found")
    return json.loads(text[start:end + 1])


def validate_plan(plan: Plan, pack: Pack, limits: Limits) -> Plan:
    ids = [t.id for t in plan.tasks]
    if len(set(ids)) != len(ids):
        raise ValueError("task ids must be unique")
    role_ids = {r.id for r in pack.roles}
    for t in plan.tasks:
        if t.role not in role_ids:
            raise ValueError(f"task {t.id} uses unknown role '{t.role}'; allowed: {sorted(role_ids)}")
        bad = [d for d in t.depends_on if d not in ids or d == t.id]
        if bad:
            raise ValueError(f"task {t.id} depends on unknown task(s) {bad}")
        # Budgets belong to the pack, not to the manager model: a small local model once planned 2000 tokens for a task
        # that needs tens of thousands, and the run died on its first tool step. Whatever the plan says, the role's budget applies.
        t.token_budget = pack.role(t.role).token_budget
    cap = min(pack.max_waiters, limits.max_waiters_hard_cap)
    used = {t.role for t in plan.tasks}
    if len(used) > cap:
        raise ValueError(f"plan uses {len(used)} roles but at most {cap} are allowed")
    done: set[str] = set()  # cycle check: repeatedly peel off tasks whose deps are done
    while len(done) < len(ids):
        ready = {t.id for t in plan.tasks if t.id not in done and set(t.depends_on) <= done}
        if not ready:
            raise ValueError("task dependencies contain a cycle")
        done |= ready
    if plan.final_task is None:
        needed = {d for t in plan.tasks for d in t.depends_on}
        sinks = [t.id for t in plan.tasks if t.id not in needed]
        plan.final_task = sinks[-1]
    elif plan.final_task not in ids:
        raise ValueError(f"final_task '{plan.final_task}' is not a task id")
    if pack.require_citations:
        searchers = {r.id for r in pack.roles if "kb_search" in r.tools}
        if not any(plan.task(t).role in searchers for t in plan.ancestors(plan.final_task)):
            raise ValueError("this pack requires citations, so the final task must depend (directly or not) on a "
                              f"task whose role can search the knowledge base (one of {sorted(searchers)})")
    return plan


async def ask_json(llm: LLM, messages: list[dict], model_cls: type[BaseModel], *, ledger: Ledger,
                   validate=None, what: str, trace_id: str | None = None):
    """Manager call -> validated pydantic object. One repair retry, then ManagerError."""
    messages = list(messages)
    last_err = ""
    for attempt in range(2):
        res = await llm.complete("manager", messages, ledger=ledger, agent_id="manager", json_mode=True,
                                trace_id=trace_id)
        try:
            obj = model_cls.model_validate(extract_json(res.content))
            return (validate(obj) if validate else obj), res
        except (ValueError, ValidationError) as e:
            last_err = str(e)
            messages += [{"role": "assistant", "content": res.content},
                         {"role": "user", "content": f"That reply was invalid: {last_err}\n"
                          "Reply again with ONLY the corrected JSON."}]
    raise ManagerError(f"The manager could not produce a valid {what}: {last_err[:300]}")

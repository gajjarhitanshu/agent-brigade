"""Generic waiter runner: role prompt + allowed tools + token budget -> output text."""
import json
import time

from app.engine.manager import render
from app.engine.state import RunCtx
from app.events.schema import EventType
from app.llm.adapter import BudgetExceeded, Usage

MAX_STEPS = 6
MAX_LISTED_CHUNKS = 20
TOOL_RESULT_CHARS = 12_000


def _args(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        v = json.loads(raw or "{}")
        return v if isinstance(v, dict) else {}
    except json.JSONDecodeError:
        return {}


def chunk_list(chunks: dict) -> str:
    return "\n".join(f"- {cid} ({c['document']}" + (f", page {c['page']}" if c.get("page") else "") + ")"
                     for cid, c in list(chunks.items())[:MAX_LISTED_CHUNKS])


def build_user_message(rc: RunCtx, task: dict, upstream: dict[str, str], previous: str | None,
                       feedback: str | None, chunks: dict | None = None) -> str:
    parts = [f"Order: {rc.question}", f"Your task ({task['id']}): {task['instruction']}"]
    if upstream:
        parts.append("Results from earlier tasks:\n" + "\n\n".join(f"[{k}]\n{v}" for k, v in upstream.items()))
    if chunks:
        parts.append("Knowledge-base chunks retrieved so far. These are the ONLY valid citations, written as "
                     "[chunk:<id>] with the full id:\n" + chunk_list(chunks))
    if feedback:
        parts.append(f"Your previous attempt was rejected.\nPrevious attempt:\n{previous or ''}\n\n"
                     f"Reviewer feedback: {feedback}\nFix these problems.")
    return "\n\n".join(parts)


async def run_task(rc: RunCtx, *, task: dict, agent_id: str, upstream: dict[str, str],
                   previous: str | None, feedback: str | None, attempt: int, chunks: dict | None = None) -> dict:
    role = rc.pack.role(task["role"])
    system = render("waiter", role=role.id, role_prompt=role.prompt, documents=rc.docs_text)
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": build_user_message(rc, task, upstream, previous, feedback, chunks)}]
    specs = rc.deps.registry.specs(role.tools)
    ledger_key = f"{agent_id}/{task['id']}/{attempt}"  # token budget applies per task attempt
    budget = task.get("token_budget") or role.token_budget
    usage, retrieved, output = Usage(), {}, ""
    used_tools, nudged = False, False
    t0 = time.monotonic()

    await rc.emit(EventType.TASK_STARTED, agent_id, task["id"], role=role.id,
                  instruction=task["instruction"], attempt=attempt)
    try:
        for step in range(MAX_STEPS + 1):
            last = step == MAX_STEPS
            res = await rc.deps.llm.complete(role.model, messages, ledger=rc.ledger, agent_id=ledger_key,
                                             token_budget=budget, tools=None if last or not specs else specs,
                                             trace_id=rc.trace_id)
            usage.prompt += res.usage.prompt
            usage.completion += res.usage.completion
            if res.content:
                output = res.content
            if not res.tool_calls and specs and not used_tools and not nudged and not last:
                # Small local models sometimes answer from memory instead of using their tools. Nudge once.
                nudged = True
                messages += [{"role": "assistant", "content": res.content or ""},
                             {"role": "user", "content": "You must use your tools before answering; do not answer from "
                              "memory. Call the right tool now, then answer from its results."}]
                continue
            if not res.tool_calls or last:
                break
            used_tools = True
            messages.append({"role": "assistant", "content": res.content or "", "tool_calls": [
                {"id": c["id"] or f"call_{i}", "type": "function",
                 "function": {"name": c["name"], "arguments": json.dumps(_args(c["arguments"]))}}
                for i, c in enumerate(res.tool_calls)]})
            for i, c in enumerate(res.tool_calls):
                args = _args(c["arguments"])
                await rc.emit(EventType.TOOL_CALLED, agent_id, task["id"], tool=c["name"], args=args)
                out = await rc.deps.registry.call(c["name"], args, rc.tool_ctx, allowed=role.tools)
                if c["name"] == "kb_search" and "result" in out:
                    chunks = [{k: h[k] for k in ("chunk_id", "document", "page", "heading")} for h in out["result"]]
                    retrieved.update({h["chunk_id"]: {"document": h["document"], "page": h["page"],
                                                      "heading": h["heading"]} for h in chunks})
                    await rc.emit(EventType.KNOWLEDGE_RETRIEVED, agent_id, task["id"],
                                  query=args.get("query", ""), chunks=chunks)
                messages.append({"role": "tool", "tool_call_id": c["id"] or f"call_{i}",
                                 "content": json.dumps(out)[:TOOL_RESULT_CHARS]})
    except BudgetExceeded as e:
        if not output:
            raise RuntimeError(f"{agent_id} ({role.id}) ran out of token budget before producing output") from e
    ms = int((time.monotonic() - t0) * 1000)
    await rc.emit(EventType.TASK_COMPLETED, agent_id, task["id"], role=role.id, output=output[:4000],
                  tokens=usage.total, duration_ms=ms)
    return {"output": output, "retrieved": retrieved,
            "spend": {agent_id: {"prompt": usage.prompt, "completion": usage.completion, "ms": ms}}}

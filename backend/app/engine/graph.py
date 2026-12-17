"""LangGraph flow: intake -> plan -> hire -> dispatch <-> waiter (parallel) -> review -> assemble -> serve."""
import time
import uuid

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send, interrupt

from app.engine.claims import assumption_phrases, uncited_claims
from app.engine.manager import (
    ManagerError,
    Plan,
    Review,
    ask_json,
    render,
    validate_plan,
)
from app.engine.quotes import describe, mark_unverified, verify_quotes
from app.engine.runs import set_status
from app.engine.state import RunCtx, RunState, cited_ids
from app.engine.waiter import chunk_list, run_task
from app.events.schema import EventType as T

OTHERS_CHARS = 1500
NOT_FOUND = "NOT FOUND IN THE DOCUMENTS"


def build_graph(rc: RunCtx, checkpointer=None):
    pack, limits = rc.pack, rc.deps.models.limits

    def plan_of(state) -> Plan:
        return Plan.model_validate(state["plan"])

    async def intake(state: RunState):
        await rc.emit(T.ORDER_RECEIVED, "manager", question=rc.question, pack_id=pack.id,
                      documents=[d["name"] for d in rc.docs])
        return {"started_at": time.time(), "retries": 0, "flagged": False, "announced": [],
                "feedback": {}, "previous": {}}

    async def plan(state: RunState):
        messages = [{"role": "system", "content": render(
            "plan", goal=pack.goal, question=rc.question, documents=rc.docs_text,
            max_waiters=min(pack.max_waiters, limits.max_waiters_hard_cap),
            citation_rule=("- Citations are required: the task that produces the final answer must depend on a task whose "
                           "role can search the knowledge base (kb_search), so that every claim can cite a chunk.")
            if pack.require_citations else "",
            roles="\n".join(f"- {r.id}: {r.prompt} (tools: {', '.join(r.tools) or 'none'})" for r in pack.roles))}]
        p, res = await ask_json(rc.deps.llm, messages, Plan, ledger=rc.ledger, what="plan", trace_id=rc.trace_id,
                                validate=lambda x: validate_plan(x, pack, limits))
        await rc.emit(T.PLAN_CREATED, "manager", summary=p.summary, final_task=p.final_task,
                      tasks=[t.model_dump() for t in p.tasks], model=res.model, fell_back=res.fell_back,
                      fallback_reason=res.fallback_reason)
        return {"plan": p.model_dump(),
                "spend": {"manager": {"prompt": res.usage.prompt, "completion": res.usage.completion, "ms": 0}}}

    async def hire(state: RunState):
        waiters = {}
        for role_id in dict.fromkeys(t.role for t in plan_of(state).tasks):
            agent_id = f"waiter-{len(waiters) + 1}"
            waiters[role_id] = agent_id
            r = pack.role(role_id)
            await rc.emit(T.WAITER_HIRED, agent_id, role=role_id, tools=r.tools, token_budget=r.token_budget)
        return {"waiters": waiters}

    async def dispatch(state: RunState):
        p, done = plan_of(state), set(state.get("results", {}))
        ready, announced = [], list(state["announced"])
        for t in p.tasks:
            if t.id in done:
                continue
            missing = [d for d in t.depends_on if d not in done]
            if not missing:
                ready.append(t.id)
            elif t.id not in announced:
                announced.append(t.id)
                await rc.emit(T.TASK_WAITING, state["waiters"][t.role], t.id, waiting_on=missing)
        if not ready and len(done) < len(p.tasks):
            raise RuntimeError("scheduler stalled: no runnable task")
        return {"ready": ready, "announced": announced}

    def route_dispatch(state: RunState):
        if not state["ready"]:
            return "review"
        p, results = plan_of(state), state.get("results", {})
        return [Send("waiter", {
            "task": p.task(tid).model_dump(),
            "agent_id": state["waiters"][p.task(tid).role],
            "upstream": {d: results[d]["output"] for d in p.task(tid).depends_on},
            "previous": state["previous"].get(tid), "feedback": state["feedback"].get(tid),
            "attempt": state["retries"], "chunks": state.get("retrieved", {}),
        }) for tid in state["ready"]]

    async def waiter(inp: dict):
        task = inp["task"]
        out = await run_task(rc, task=task, agent_id=inp["agent_id"], upstream=inp["upstream"],
                             previous=inp["previous"], feedback=inp["feedback"], attempt=inp["attempt"],
                             chunks=inp["chunks"])
        return {"results": {task["id"]: {"output": out["output"], "agent_id": inp["agent_id"],
                                         "role": task["role"], "attempt": inp["attempt"]}},
                "retrieved": out["retrieved"], "spend": out["spend"]}

    async def review(state: RunState):
        p, results, retrieved = plan_of(state), state["results"], state.get("retrieved", {})
        answer = results[p.final_task]["output"]
        attempt = state["retries"]
        if rc.deps.debug_force_bad_answer and attempt == 0:  # DEV ONLY: simulate a hallucinated citation
            answer += f" [chunk:{uuid.uuid4()}]"
        cites = cited_ids(answer)
        bogus = [c for c in cites if c not in retrieved]
        reason: str | None = None
        model_info: dict = {"model": "deterministic-check", "fell_back": False}
        if bogus:  # deterministic check: every [chunk:...] must be an id the knowledge base returned
            reason = ("The answer cites chunk ids that were never retrieved: " + ", ".join(bogus)
                      + ". Cite only these valid chunk ids, written as [chunk:<id>] with the full id:\n"
                      + chunk_list(retrieved))
        elif pack.require_citations and not cites and not (pack.allow_not_found and NOT_FOUND in answer.upper()):
            reason = ("The answer has no citations. Cite every claim as [chunk:<id>], using these valid ids:\n"
                      + chunk_list(retrieved))
        elif pack.verify_quotes:
            texts = {cid: c.get("text", "") for cid, c in retrieved.items()}
            problems = verify_quotes(answer, texts)
            if problems:
                reason = describe(problems, texts)
        if reason is None and pack.no_assumptions:
            guesses = assumption_phrases(answer)
            if guesses:
                reason = ("The answer rests on an assumption: " + " | ".join(f'"{g}"' for g in guesses[:2])
                          + "\nDo not assume. Find the clause that states it (search again), or write NOT FOUND IN THE DOCUMENTS "
                            "for that point and do not calculate from a guess.")
        if reason is None and pack.cite_every_claim:
            loose = uncited_claims(answer, set(retrieved))
            if loose:
                reason = ("These statements carry no [chunk:<id>] citation:\n"
                          + "\n".join(f"{i}. {u[:200]}" for i, u in enumerate(loose[:3], 1))
                          + (f"\n(and {len(loose) - 3} more)" if len(loose) > 3 else "")
                          + "\nCite each statement with a chunk id from the retrieved list, or delete it.")
        if reason:
            failed = ("quotes_are_verbatim" if reason.startswith("Some quotations") else
                      "answers_the_question" if reason.startswith("The answer rests on an assumption") else "every_claim_cited")
            verdict = Review(passed=False, failed_checks=[failed],
                             retry_tasks=[p.final_task], reason=reason)
        else:
            others = "\n".join(f"[{k}] {v['output'][:OTHERS_CHARS]}" for k, v in results.items()
                               if k != p.final_task) or "(none)"
            msgs = [{"role": "system", "content": render(
                "review", question=rc.question, checklist="\n".join(f"- {c}" for c in pack.review_checklist),
                final_task=p.final_task, answer=answer, others=others,
                chunk_ids=", ".join(list(retrieved)[:40]) or "(none)")}]
            verdict, res = await ask_json(rc.deps.llm, msgs, Review, ledger=rc.ledger, what="review",
                                          trace_id=rc.trace_id)
            model_info = {"model": res.model, "fell_back": res.fell_back, "fallback_reason": res.fallback_reason}
            spend = {"manager": {"prompt": res.usage.prompt, "completion": res.usage.completion, "ms": 0}}
        update = {} if reason else {"spend": spend}  # deterministic rejections cost no manager tokens
        if verdict.passed:
            await rc.emit(T.REVIEW_PASSED, "manager", attempt=attempt, checks=pack.review_checklist, **model_info)
            return {**update, "review": verdict.model_dump()}
        ids = {t for t in verdict.retry_tasks if t in results} or {p.final_task}
        final = attempt >= limits.max_review_retries
        await rc.emit(T.REVIEW_REJECTED, "manager", attempt=attempt, reason=verdict.reason,
                      failed_checks=verdict.failed_checks, retry_tasks=sorted(ids), giving_up=final, **model_info)
        if final:  # retries exhausted: serve it, but flagged
            return {**update, "review": verdict.model_dump(), "flagged": True}
        redo = p.dependents_closure(ids)
        return {**update, "review": verdict.model_dump(), "retries": attempt + 1,
                "results": {t: None for t in redo},
                "announced": [t for t in state["announced"] if t not in redo],
                "feedback": {**state["feedback"], **{t: verdict.reason for t in ids}},
                "previous": {**state["previous"], **{t: results[t]["output"] for t in ids}}}

    def route_review(state: RunState):
        return "assemble" if state["review"]["passed"] or state["flagged"] else "dispatch"

    async def assemble(state: RunState):
        p, retrieved = plan_of(state), state.get("retrieved", {})
        answer = state["results"][p.final_task]["output"]
        unverified = []
        if pack.verify_quotes:   # safety net: whatever the review decided, a failed quote is never served as a real quotation
            unverified = verify_quotes(answer, {cid: c.get("text", "") for cid, c in retrieved.items()})
            answer = mark_unverified(answer, unverified)
        cited = [c for c in cited_ids(answer) if c in retrieved]
        sources = [{"chunk_id": c, **{k: v for k, v in retrieved[c].items() if k != "text"}} for c in cited]   # lean: no clause text
        template = (rc.deps.templates_dir / pack.output_template).read_text()
        rendered = template.replace("{{ answer }}", answer).replace(
            "{{ sources }}", "\n".join(f"- {s['document']}" + (f", {s['heading']}" if s.get("heading") else "")
                                       + (f", page {s['page']}" if s["page"] else "")
                                       + f" [chunk:{s['chunk_id']}]" for s in sources) or "(no sources cited)")
        rendered = rendered.replace("{{ disclaimer }}", pack.disclaimer)
        return {"final": {"answer": rendered, "raw_answer": answer, "sources": sources, "unverified_quotes": len(unverified),
                          "disclaimer": pack.disclaimer},
                **({"flagged": True} if unverified else {})}

    async def request_approval(state: RunState):
        used = sum(v["prompt"] + v["completion"] for v in state.get("spend", {}).values())
        await set_status(rc.deps.sessions, rc.run_id, "awaiting_approval", tokens=used)   # counts against today's budget even if never approved
        await rc.emit(T.APPROVAL_REQUESTED, "manager", answer=state["final"]["answer"],
                      sources=state["final"]["sources"], flagged=state["flagged"])
        return {"approval_requested_at": time.time()}

    async def await_approval(state: RunState):
        # Nothing before interrupt(): on resume this node re-runs from the top, so it must be idempotent.
        interrupt({"run_id": str(rc.run_id), "awaiting": "approval"})
        waited = int((time.time() - state["approval_requested_at"]) * 1000)
        await rc.emit(T.APPROVAL_GIVEN, "user", approved=True, waited_ms=waited)
        return {"approval_wait_ms": waited}

    async def serve(state: RunState):
        spend, by_agent = state["spend"], {a: r for r, a in state["waiters"].items()}
        rows, total_tokens, total_cost = [], 0, 0.0
        for agent, s in spend.items():
            role = "manager" if agent == "manager" else rc.pack.role(by_agent[agent]).model
            tokens = s["prompt"] + s["completion"]
            cost = rc.deps.llm.cost(role, tokens)
            total_tokens, total_cost = total_tokens + tokens, total_cost + cost
            rows.append({"agent_id": agent, "role": "manager" if agent == "manager" else by_agent[agent],
                         "prompt_tokens": s["prompt"], "completion_tokens": s["completion"],
                         "tokens": tokens, "duration_ms": s["ms"], "cost_usd": round(cost, 6)})
        bill = {"duration_ms": int((time.time() - state["started_at"]) * 1000) - state.get("approval_wait_ms", 0), "tokens": total_tokens,
                "cost_usd": round(total_cost, 6), "agents": rows}
        result = {**state["final"], "bill": bill, "flagged": state["flagged"]}
        await set_status(rc.deps.sessions, rc.run_id, "served", result, tokens=bill["tokens"])  # persist before the terminal event
        await rc.emit(T.ORDER_SERVED, "manager", **result)
        return {"final": result}

    g = StateGraph(RunState)
    for name, fn in [("intake", intake), ("plan", plan), ("hire", hire), ("dispatch", dispatch),
                     ("waiter", waiter), ("review", review), ("assemble", assemble), ("request_approval", request_approval),
                     ("await_approval", await_approval), ("serve", serve)]:
        g.add_node(name, fn)
    g.add_edge(START, "intake")
    g.add_edge("intake", "plan")
    g.add_edge("plan", "hire")
    g.add_edge("hire", "dispatch")
    g.add_conditional_edges("dispatch", route_dispatch, ["waiter", "review"])
    g.add_edge("waiter", "dispatch")
    g.add_conditional_edges("review", route_review, ["assemble", "dispatch"])
    g.add_edge("assemble", "request_approval")
    g.add_edge("request_approval", "await_approval")
    g.add_edge("await_approval", "serve")
    g.add_edge("serve", END)
    return g.compile(checkpointer=checkpointer)


__all__ = ["ManagerError", "build_graph"]

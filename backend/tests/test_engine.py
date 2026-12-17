import asyncio
import json
import re
import uuid
from types import SimpleNamespace as NS

import pymupdf
import pytest
from langgraph.checkpoint.memory import MemorySaver

from app.engine.manager import Plan, extract_json, validate_plan
from app.engine.runner import resume_order, run_order
from app.engine.runs import create_run, get_run
from app.engine.state import Deps
from app.events.schema import EventType as T
from app.llm.adapter import LLM
from app.llm.config import Limits, load_models_config
from app.packs.loader import PACKS_DIR, load_pack
from app.tools import default_registry
from tests.conftest import TEST_MODELS

UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
PLAN = {"summary": "read, research, write, check", "final_task": "t3", "tasks": [
    {"id": "t1", "role": "reader", "instruction": "Read the report", "depends_on": []},
    {"id": "t2", "role": "researcher", "instruction": "Find revenue evidence", "depends_on": []},
    {"id": "t3", "role": "writer", "instruction": "Write the answer", "depends_on": ["t1", "t2"]},
    {"id": "t4", "role": "checker", "instruction": "Check the answer", "depends_on": ["t3"]}]}


def reply(content="", tool=None, p=100, c=20):
    tc = [NS(id="call_1", function=NS(name=tool[0], arguments=json.dumps(tool[1])))] if tool else None
    return NS(choices=[NS(message=NS(content=content, tool_calls=tc))], usage=NS(prompt_tokens=p, completion_tokens=c))


class ScriptedLLM:
    """Plays manager and waiters. Behaviour switches let tests force specific failures."""

    def __init__(self):
        self.plan_replies = [json.dumps(PLAN)]
        self.review_mode = "pass"          # pass | reject_once | always_reject
        self.writer_cites = "good_after_feedback"   # good | bad_first | numeric_first | none_first
        self.fail_models: set[str] = set()
        self.review_calls = 0
        self.writer_calls = 0
        self.models_used: list[str] = []
        self.writer_users: list[str] = []
        self.researcher_skips_tool_once = False
        self.researcher_loops = False
        self.researcher_date_mode = False
        self.researcher_msgs: list[list] = []
        self.researcher_calls: list[dict] = []

    async def __call__(self, model, messages, max_tokens=None, tools=None, response_format=None, **kw):
        self.models_used.append(model)
        if model in self.fail_models:
            raise RuntimeError("401 invalid api key")
        await asyncio.sleep(0.03)
        system = messages[0]["content"]
        if system.startswith("# PLAN"):
            return reply(self.plan_replies.pop(0) if len(self.plan_replies) > 1 else self.plan_replies[0])
        if system.startswith("# REVIEW"):
            self.review_calls += 1
            ok = self.review_mode == "pass" or (self.review_mode == "reject_once" and self.review_calls > 1)
            return reply(json.dumps({"passed": ok, "failed_checks": [] if ok else ["no_contradictions"],
                                     "reason": "" if ok else "Contradiction between paragraphs.",
                                     "retry_tasks": [] if ok else ["t3"]}))
        role = re.search(r"You are the (\w+) on a team", system).group(1)
        tool_msgs = [m for m in messages if m["role"] == "tool"]
        user = messages[1]["content"]
        if role == "reader":
            if not tool_msgs:
                stored = re.search(r"\(file: ([^)]+)\)", system).group(1)
                return reply(tool=("pdf_parse", {"file": stored}))
            return reply("Facts: revenue was 40 million dollars.")
        if role == "researcher" and self.researcher_date_mode:
            self.researcher_msgs.append([m for m in messages if m["role"] == "tool"])
            toolmsgs = [m for m in messages if m["role"] == "tool"]
            if not toolmsgs:     # first: an INVENTED date
                return reply(tool=("date_calc", {"operation": "add", "date": "2031-05-05", "amount": 90, "unit": "days"}))
            if len(toolmsgs) == 1:   # after being refused: search for the real clause
                return reply(tool=("kb_search", {"query": "revenue"}))
            if len(toolmsgs) == 2:   # now a GROUNDED date (the date written in the report), computed with the tool
                return reply(tool=("date_calc", {"operation": "add", "date": "15 March 2025", "amount": 90, "unit": "days"}))
            return reply("Deadline computed from the document: 2025-06-13.")
        if role == "researcher" and self.researcher_loops:
            self.researcher_calls.append({"tools": bool(tools), "wrap": any("nearly out of budget" in str(m.get("content")) for m in messages)})
            if tools:
                return reply(tool=("kb_search", {"query": "revenue"}))
            return reply("Final findings from what was gathered: revenue was 40 million.")
        if role == "researcher":
            nudged = any("must use your tools" in str(m.get("content")) for m in messages)
            if not tool_msgs and self.researcher_skips_tool_once and not nudged:
                return reply("From memory: revenue was 40 million [chunk:1]")
            if not tool_msgs:
                return reply(tool=("kb_search", {"query": "revenue"}))
            chunk = json.loads(tool_msgs[-1]["content"])["result"][0]["chunk_id"]
            return reply(f"Evidence: revenue grew to 40 million [chunk:{chunk}]")
        if role == "writer":
            self.writer_calls += 1
            self.writer_users.append(user)
            real = re.search(UUID, user).group(0)
            has_feedback = "Reviewer feedback" in user
            first = not has_feedback
            if self.writer_cites == "none_first" and first:
                return reply("Revenue was 40 million dollars.")
            if self.writer_cites == "assumes_first" and first:
                return reply(f"Revenue was 40 million dollars, which is assumed to be the 2025 figure [chunk:{real}].")
            if self.writer_cites in ("assumes_first", "notfound_tag"):
                tail = "\n- Indemnity [chunk:NOT FOUND IN THE DOCUMENTS]" if self.writer_cites == "notfound_tag" else ""
                return reply(f"Revenue was 40 million dollars in 2025 [chunk:{real}]." + tail)
            if self.writer_cites == "uncited_claim_first" and first:
                return reply(f"Revenue was 40 million dollars [chunk:{real}].\nThe company also reported strong growth across many different regions of the world.")
            if self.writer_cites == "uncited_claim_first":
                return reply(f"Revenue was 40 million dollars [chunk:{real}].")
            if self.writer_cites == "not_found":
                return reply("## Short answer\nNOT FOUND IN THE DOCUMENTS. Searched for: revenue, income.")
            if self.writer_cites in ("bad_quote_first", "bad_quote_always") and (first or self.writer_cites == "bad_quote_always"):
                return reply(f'The report says "Revenue shrank to 40 million dollars in 2025" [chunk:{real}].')
            if self.writer_cites in ("bad_quote_first", "bad_quote_always", "good_quote"):
                return reply(f'The report says "Revenue grew to 40 million dollars in 2025" [chunk:{real}].')
            cite = {"bad_first": str(uuid.uuid4()), "numeric_first": "2"}.get(self.writer_cites if first else "", real)
            return reply(f"Revenue was 40 million dollars [chunk:{cite}]")
        return reply("No problems found.")


def make_pdf(path):
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Annual report. Revenue grew to 40 million dollars in 2025. Signed on 15 March 2025.")
    doc.save(path)


@pytest.fixture
async def env(bus, kb, tmp_path):
    cfg = load_models_config(TEST_MODELS, env={"GEMINI_MODEL": "g", "LOCAL_CHAT_MODEL": "l", "LOCAL_EMBED_MODEL": "e"})
    fake = ScriptedLLM()
    llm = LLM(cfg, backend=fake)
    pdf = tmp_path / "r.pdf"
    make_pdf(pdf)
    doc, _ = await kb.ingest("report.pdf", pdf.read_bytes())
    deps = Deps(sessions=bus.sessions, bus=bus, llm=llm, registry=default_registry(), kb=kb,
                packs={"demo_research": load_pack(PACKS_DIR / "demo_research.yaml", models=cfg)},
                models=cfg, templates_dir=PACKS_DIR / "templates", checkpointer=MemorySaver())

    async def go(approve=True):
        run = await create_run(bus.sessions, "demo_research", "How much revenue did we make?", [str(doc.id)])
        await run_order(deps, run.id)
        if approve and (await get_run(bus.sessions, run.id)).status == "awaiting_approval":
            await resume_order(deps, run.id)
        events = await bus.list_after(run.id)
        return run.id, events, await get_run(bus.sessions, run.id)

    return NS(fake=fake, go=go, deps=deps, doc=doc)


def types(events):
    return [e.type for e in events]


async def test_happy_path(env):
    _run_id, events, run = await env.go()
    t = types(events)
    assert t[0] == T.ORDER_RECEIVED and t[1] == T.PLAN_CREATED and t[-1] == T.ORDER_SERVED
    assert t.count(T.WAITER_HIRED) == 4 and T.REVIEW_PASSED in t and T.REVIEW_REJECTED not in t
    assert [e.seq for e in events] == list(range(1, len(events) + 1))
    assert run.status == "served" and not run.result["flagged"]
    assert "40 million" in run.result["answer"] and "report.pdf" in run.result["answer"]
    assert run.result["sources"][0]["document"] == "report.pdf"
    assert any(e.type == T.TOOL_CALLED and e.payload["tool"] == "pdf_parse" for e in events)
    assert any(e.type == T.KNOWLEDGE_RETRIEVED and e.payload["chunks"] for e in events)


async def test_independent_tasks_run_in_parallel(env):
    _, events, _ = await env.go()
    started = {e.task_id: e.seq for e in events if e.type == T.TASK_STARTED}
    first_done = min(e.seq for e in events if e.type == T.TASK_COMPLETED)
    assert started["t1"] < first_done and started["t2"] < first_done  # both running at once
    waiting = [e for e in events if e.type == T.TASK_WAITING]
    assert {e.task_id for e in waiting} == {"t3", "t4"}
    assert started["t3"] > first_done  # dependent task waited


async def test_bill(env):
    _, _events, run = await env.go()
    bill = run.result["bill"]
    assert bill["tokens"] > 0 and bill["duration_ms"] >= 0
    roles = {a["role"] for a in bill["agents"]}
    assert {"manager", "reader", "researcher", "writer", "checker"} <= roles
    assert sum(a["tokens"] for a in bill["agents"]) == bill["tokens"]


async def test_manager_rejection_then_retry_succeeds(env):
    env.fake.review_mode = "reject_once"
    _, events, run = await env.go()
    t = types(events)
    assert t.index(T.REVIEW_REJECTED) < t.index(T.REVIEW_PASSED)
    assert env.fake.writer_calls == 2
    starts = [e for e in events if e.type == T.TASK_STARTED]
    assert [e.task_id for e in starts].count("t3") == 2 and [e.task_id for e in starts].count("t4") == 2
    assert [e.task_id for e in starts].count("t1") == 1  # only affected tasks redone
    assert run.status == "served" and not run.result["flagged"]


async def test_bad_citation_caught_without_asking_manager(env):
    env.fake.writer_cites = "bad_first"
    _, events, run = await env.go()
    rej = [e for e in events if e.type == T.REVIEW_REJECTED]
    assert len(rej) == 1 and "never retrieved" in rej[0].payload["reason"]
    assert env.fake.review_calls == 1  # only the second review reached the manager
    assert run.status == "served" and not run.result["flagged"]


async def test_retries_exhausted_serves_flagged(env):
    env.fake.review_mode = "always_reject"
    _, events, run = await env.go()
    rej = [e for e in events if e.type == T.REVIEW_REJECTED]
    assert len(rej) == 3 and rej[-1].payload["giving_up"]  # first try + 2 retries
    assert types(events)[-1] == T.ORDER_SERVED and run.result["flagged"] is True


async def test_plan_repaired_after_invalid_json(env):
    env.fake.plan_replies = ["this is not json", json.dumps(PLAN)]
    _, events, run = await env.go()
    assert T.PLAN_CREATED in types(events) and run.status == "served"


async def test_run_fails_readably_when_plan_stays_invalid(env):
    bad = dict(PLAN, tasks=[dict(PLAN["tasks"][0], role="chef")])
    env.fake.plan_replies = [json.dumps(bad)]
    _, events, run = await env.go()
    assert types(events)[-1] == T.RUN_FAILED and run.status == "failed"
    assert "unknown role 'chef'" in events[-1].payload["message"]


async def test_manager_falls_back_to_local_model(env):
    env.fake.fail_models = {"g"}  # Gemini rejects the key
    _, events, run = await env.go()
    plan_ev = next(e for e in events if e.type == T.PLAN_CREATED)
    assert plan_ev.payload["fell_back"] is True and run.status == "served"


async def test_unknown_pack_fails_cleanly(env, bus):
    run = await create_run(bus.sessions, "nope", "q?", [])
    await run_order(env.deps, run.id)
    last = (await bus.list_after(run.id))[-1]
    assert last.type == T.RUN_FAILED and "pack 'nope' not found" in last.payload["message"]


# --- plan validation unit tests ---
@pytest.fixture
def pack():
    cfg = load_models_config(TEST_MODELS, env={"GEMINI_MODEL": "g", "LOCAL_CHAT_MODEL": "l", "LOCAL_EMBED_MODEL": "e"})
    p = load_pack(PACKS_DIR / "demo_research.yaml", models=cfg)
    p.require_citations = False  # the citation rule has its own tests below
    return p


def mk(*tasks):
    return Plan(tasks=[{"id": i, "role": r, "instruction": "x", "depends_on": d} for i, r, d in tasks])


def test_validate_rejects_cycle(pack):
    with pytest.raises(ValueError, match="cycle"):
        validate_plan(mk(("a", "reader", ["b"]), ("b", "writer", ["a"])), pack, Limits())


def test_validate_rejects_unknown_dependency(pack):
    with pytest.raises(ValueError, match="unknown task"):
        validate_plan(mk(("a", "reader", ["zzz"])), pack, Limits())


def test_validate_role_cap(pack):
    pack.max_waiters = 2
    with pytest.raises(ValueError, match="at most 2"):
        validate_plan(mk(("a", "reader", []), ("b", "writer", []), ("c", "checker", [])), pack, Limits())


def test_the_pack_budget_always_applies_whatever_the_manager_plans_and_the_final_sink_is_picked(pack):
    p = mk(("a", "reader", []), ("b", "writer", ["a"]))
    p.tasks[0].token_budget = 10**9          # too generous: capped
    p.tasks[1].token_budget = 2000           # too stingy (a real local manager did this): raised to the pack's budget
    out = validate_plan(p, pack, Limits())
    assert out.tasks[0].token_budget == 20000 and out.tasks[1].token_budget == 15000
    assert out.final_task == "b"


def test_extract_json_handles_fences_and_chatter():
    assert extract_json('Sure!\n```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(ValueError):
        extract_json("nothing here")


# --- approval ---
async def test_pauses_for_approval_then_serves(env):
    run_id, events, run = await env.go(approve=False)
    t = types(events)
    assert t[-1] == T.APPROVAL_REQUESTED and T.ORDER_SERVED not in t
    assert run.status == "awaiting_approval" and run.result is None
    assert "40 million" in events[-1].payload["answer"]

    await asyncio.sleep(0.2)  # human thinking time
    await resume_order(env.deps, run_id)
    events = await env.deps.bus.list_after(run_id)
    t = types(events)
    assert t[-3:] == [T.APPROVAL_REQUESTED, T.APPROVAL_GIVEN, T.ORDER_SERVED]
    given = next(e for e in events if e.type == T.APPROVAL_GIVEN)
    assert given.payload["waited_ms"] >= 200
    # the human's thinking time is not part of the billed duration
    run = await get_run(env.deps.sessions, run_id)
    assert run.status == "served"
    assert run.result["bill"]["duration_ms"] < given.payload["waited_ms"] + 2000
    assert [e.seq for e in events] == list(range(1, len(events) + 1))  # no duplicated pre-interrupt events
    assert t.count(T.APPROVAL_REQUESTED) == 1


async def test_failure_during_resume_is_reported(env):
    run_id, _, _ = await env.go(approve=False)
    env.deps.packs = {}  # pack vanished between pause and resume
    await resume_order(env.deps, run_id)
    last = (await env.deps.bus.list_after(run_id))[-1]
    assert last.type == T.RUN_FAILED and "not found" in last.payload["message"]


@pytest.mark.parametrize("mode,fragment", [("numeric_first", "never retrieved: 2"), ("none_first", "no citations")])
async def test_malformed_or_missing_citations_rejected_deterministically(env, mode, fragment):
    env.fake.writer_cites = mode
    _, events, run = await env.go()
    rej = [e for e in events if e.type == T.REVIEW_REJECTED]
    assert len(rej) == 1 and fragment in rej[0].payload["reason"]
    assert env.fake.review_calls == 1 and run.status == "served" and not run.result["flagged"]


async def test_plan_without_searching_task_is_refused_when_citations_required(env):
    no_search = {"summary": "s", "final_task": "t2", "tasks": [
        {"id": "t1", "role": "reader", "instruction": "read", "depends_on": []},
        {"id": "t2", "role": "writer", "instruction": "write", "depends_on": ["t1"]}]}
    env.fake.plan_replies = [json.dumps(no_search), json.dumps(PLAN)]  # repaired on the second try
    _, events, run = await env.go()
    assert run.status == "served" and next(e for e in events if e.type == T.PLAN_CREATED).payload["tasks"][1]["role"] == "researcher"
    env.fake.plan_replies = [json.dumps(no_search)]
    _, events, run = await env.go()
    assert run.status == "failed" and "requires citations" in events[-1].payload["message"]


def test_validate_citation_rule(pack):
    pack.require_citations = True
    with pytest.raises(ValueError, match="requires citations"):
        validate_plan(mk(("a", "reader", []), ("b", "writer", ["a"])), pack, Limits())
    ok = validate_plan(mk(("a", "researcher", []), ("b", "writer", ["a"])), pack, Limits())
    assert ok.final_task == "b"


def test_prompts_contain_no_example_ids_the_model_could_copy():
    """A real run once produced the literal '[chunk:3f2a9c1e-...]' copied from an example in the prompt."""
    from app.engine.manager import PROMPTS
    for f in PROMPTS.glob("*.md"):
        assert not re.search(r"[0-9a-f]{8}-", f.read_text()), f.name


async def test_review_events_record_which_model_judged(env):
    env.fake.fail_models = {"g"}
    _, events, _ = await env.go()
    passed = next(e for e in events if e.type == T.REVIEW_PASSED)
    assert passed.payload["fell_back"] is True and passed.payload["model"] == "l"


async def test_writer_is_told_exactly_which_chunk_ids_are_valid(env):
    env.fake.writer_cites = "numeric_first"
    _, events, _ = await env.go()
    retrieved = next(e for e in events if e.type == T.KNOWLEDGE_RETRIEVED).payload["chunks"]
    valid = retrieved[0]["chunk_id"]
    first, retry = env.fake.writer_users[0], env.fake.writer_users[1]
    assert "ONLY valid citations" in first and valid in first and "report.pdf" in first
    rej = next(e for e in events if e.type == T.REVIEW_REJECTED)
    assert valid in rej.payload["reason"]          # the rejection itself lists the valid ids
    assert valid in retry and "Reviewer feedback" in retry


async def test_waiter_that_skips_its_tools_is_nudged_once(env):
    env.fake.researcher_skips_tool_once = True
    _, events, run = await env.go()
    called = [e for e in events if e.type == T.TOOL_CALLED and e.task_id == "t2"]
    assert called and called[0].payload["tool"] == "kb_search"   # it searched after the nudge
    assert run.status == "served" and not run.result["flagged"]


async def test_fallback_reason_is_recorded(env):
    env.fake.fail_models = {"g"}
    _, events, _ = await env.go()
    plan_ev = next(e for e in events if e.type == T.PLAN_CREATED)
    assert "401 invalid api key" in plan_ev.payload["fallback_reason"]


# --- verify_quotes ---
@pytest.fixture
def quoting(env):
    env.deps.packs["demo_research"].verify_quotes = True
    return env


async def test_misquote_is_rejected_by_code_with_the_real_text_then_fixed(quoting):
    quoting.fake.writer_cites = "bad_quote_first"
    _, events, run = await quoting.go()
    rej = [e for e in events if e.type == T.REVIEW_REJECTED]
    assert len(rej) == 1 and rej[0].payload["failed_checks"] == ["quotes_are_verbatim"]
    assert rej[0].payload["model"] == "deterministic-check" and quoting.fake.review_calls == 1
    assert "Revenue shrank" in rej[0].payload["reason"] and "Revenue grew to 40 million dollars" in rej[0].payload["reason"]
    assert run.status == "served" and not run.result["flagged"] and run.result["unverified_quotes"] == 0
    assert '"Revenue grew to 40 million dollars in 2025"' in run.result["answer"]


async def test_a_quote_that_stays_wrong_is_served_flagged_and_visibly_marked(quoting):
    quoting.fake.writer_cites = "bad_quote_always"
    quoting.fake.review_mode = "pass"
    _, events, run = await quoting.go()
    rej = [e for e in events if e.type == T.REVIEW_REJECTED]
    assert len(rej) == 3 and rej[-1].payload["giving_up"]
    ans = run.result["answer"]
    assert run.result["flagged"] is True and run.result["unverified_quotes"] == 1
    assert "UNVERIFIED QUOTE" in ans
    assert '"Revenue shrank to 40 million dollars in 2025"' not in ans      # never shown as a plain quotation


async def test_correct_quote_passes_without_flagging(quoting):
    quoting.fake.writer_cites = "good_quote"
    _, events, run = await quoting.go()
    assert not [e for e in events if e.type == T.REVIEW_REJECTED] and run.status == "served" and not run.result["flagged"]


async def test_writer_is_shown_the_exact_clause_text_only_when_quotes_are_verified(quoting, env):
    await quoting.go()
    first = quoting.fake.writer_users[0]
    assert "Exact text of those chunks" in first and "Revenue grew to 40 million dollars in 2025" in first


async def test_quote_checking_is_off_unless_the_pack_asks_for_it(env):
    env.fake.writer_cites = "bad_quote_first"
    _, events, run = await env.go()
    assert not [e for e in events if e.type == T.REVIEW_REJECTED] and run.result["unverified_quotes"] == 0
    assert "Exact text of those chunks" not in env.fake.writer_users[0]


# --- allow_not_found ---
async def test_honest_not_found_answer_needs_no_citation_when_the_pack_allows_it(env):
    env.deps.packs["demo_research"].allow_not_found = True
    env.fake.writer_cites = "not_found"
    _, events, run = await env.go()
    assert not [e for e in events if e.type == T.REVIEW_REJECTED] and run.status == "served" and not run.result["flagged"]
    assert "NOT FOUND IN THE DOCUMENTS" in run.result["answer"] and run.result["sources"] == []


async def test_a_citation_free_answer_is_still_refused_when_the_pack_does_not_allow_not_found(env):
    env.fake.writer_cites = "not_found"
    _, events, run = await env.go()
    rej = [e for e in events if e.type == T.REVIEW_REJECTED]
    assert len(rej) == 3 and "no citations" in rej[0].payload["reason"] and run.result["flagged"] is True


async def test_served_sources_are_lean_and_carry_no_clause_text(env):
    _, _, run = await env.go()
    assert run.result["sources"] and all("text" not in s and "chunk_id" in s for s in run.result["sources"])


# --- cite_every_claim ---
async def test_an_uncited_statement_is_rejected_by_code_then_fixed(env):
    env.deps.packs["demo_research"].cite_every_claim = True
    env.fake.writer_cites = "uncited_claim_first"
    _, events, run = await env.go()
    rej = [e for e in events if e.type == T.REVIEW_REJECTED]
    assert len(rej) == 1 and rej[0].payload["failed_checks"] == ["every_claim_cited"] and rej[0].payload["model"] == "deterministic-check"
    assert "strong growth across many different regions" in rej[0].payload["reason"]
    assert run.status == "served" and not run.result["flagged"] and "strong growth" not in run.result["answer"]


async def test_per_claim_checking_is_off_unless_the_pack_asks(env):
    env.fake.writer_cites = "uncited_claim_first"
    _, events, run = await env.go()
    assert not [e for e in events if e.type == T.REVIEW_REJECTED] and "strong growth" in run.result["answer"]


# --- waiter wrap-up ---
async def test_a_waiter_that_keeps_calling_tools_is_told_to_wrap_up_and_still_delivers(env):
    env.deps.packs["demo_research"].role("researcher").token_budget = 300      # 120 tokens per fake call: wrap-up after 2 calls
    env.fake.researcher_loops = True
    _, events, run = await env.go()
    calls = env.fake.researcher_calls
    assert any(c["wrap"] and not c["tools"] for c in calls)                   # the wrap-up call had no tools
    assert len(calls) < 6                                                      # stopped by the budget, not the step cap
    done = next(e for e in events if e.type == T.TASK_COMPLETED and e.task_id == "t2")
    assert "Final findings" in done.payload["output"] and run.status == "served"


def test_the_plan_prompt_no_longer_invites_the_manager_to_set_budgets():
    from app.engine.manager import PROMPTS
    text = (PROMPTS / "plan.md").read_text()
    assert "token_budget" not in text and "Do not set token budgets" in text


# --- ground_tool_inputs ---
async def test_an_invented_date_is_refused_and_the_waiter_searches_then_uses_a_grounded_date(env):
    pack = env.deps.packs["demo_research"]
    pack.ground_tool_inputs = True
    pack.role("researcher").tools = ["kb_search", "date_calc"]
    env.fake.researcher_date_mode = True
    _, events, run = await env.go()
    calls = [e for e in events if e.type == T.TOOL_CALLED and e.task_id == "t2"]
    assert [(c.payload["tool"], bool(c.payload.get("refused"))) for c in calls] == [("date_calc", True), ("kb_search", False), ("date_calc", False)]
    first_answer = env.fake.researcher_msgs[1][0]["content"]                 # what the model was told after the refusal
    assert "does not appear in the retrieved clauses" in first_answer and "2031-05-05" in first_answer
    assert "2025-06-13" in next(e for e in events if e.type == T.TASK_COMPLETED and e.task_id == "t2").payload["output"]
    assert run.status == "served"


async def test_grounding_is_off_unless_the_pack_asks_for_it(env):
    env.deps.packs["demo_research"].role("researcher").tools = ["kb_search", "date_calc"]
    env.fake.researcher_date_mode = True
    _, events, _ = await env.go()
    first = next(e for e in events if e.type == T.TOOL_CALLED and e.task_id == "t2")
    assert first.payload["tool"] == "date_calc" and not first.payload.get("refused")


# --- no_assumptions and the NOT FOUND marker typed inside a citation ---
async def test_an_answer_that_admits_an_assumption_is_rejected_by_code_then_fixed(env):
    env.deps.packs["demo_research"].no_assumptions = True
    env.fake.writer_cites = "assumes_first"
    _, events, run = await env.go()
    rej = [e for e in events if e.type == T.REVIEW_REJECTED]
    assert len(rej) == 1 and "rests on an assumption" in rej[0].payload["reason"] and rej[0].payload["model"] == "deterministic-check"
    assert "NOT FOUND IN THE DOCUMENTS" in rej[0].payload["reason"] and run.status == "served" and "assumed" not in run.result["answer"]


async def test_assumption_checking_is_off_unless_the_pack_asks(env):
    env.fake.writer_cites = "assumes_first"
    _, events, run = await env.go()
    assert not [e for e in events if e.type == T.REVIEW_REJECTED] and "assumed" in run.result["answer"]


async def test_the_marker_typed_inside_a_citation_is_written_plainly_not_rejected(env):
    pack = env.deps.packs["demo_research"]
    pack.allow_not_found = True
    env.fake.writer_cites = "notfound_tag"
    _, events, run = await env.go()
    assert not [e for e in events if e.type == T.REVIEW_REJECTED] and not run.result["flagged"]
    assert "- Indemnity NOT FOUND IN THE DOCUMENTS" in run.result["answer"] and "[chunk:NOT FOUND" not in run.result["answer"]


# --- token accounting for the daily quota ---
async def test_tokens_are_recorded_at_the_approval_pause_and_again_when_served(env):
    run_id, _, run = await env.go(approve=False)
    paused = run.tokens_used
    assert run.status == "awaiting_approval" and paused > 0         # counted even if the human never approves
    await resume_order(env.deps, run_id)
    run = await get_run(env.deps.sessions, run_id)
    assert run.status == "served" and run.tokens_used == run.result["bill"]["tokens"] >= paused


async def test_a_failed_run_still_counts_the_tokens_it_burned(env):
    bad = dict(PLAN, tasks=[dict(PLAN["tasks"][0], role="chef")])
    env.fake.plan_replies = [json.dumps(bad)]
    _, _, run = await env.go()
    assert run.status == "failed" and run.tokens_used > 0

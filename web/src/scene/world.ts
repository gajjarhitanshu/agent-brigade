import type { RunEvent } from "@/lib/api";
import type { TaskView, WaiterView, World } from "./types";

export const initialWorld = (): World => ({
  seq: 0, question: "", documents: [], planned: false, summary: "",
  tasks: {}, taskOrder: [], waiters: {}, waiterOrder: [],
  manager: { at: "desk", status: "idle", bubble: null },
  pass: { plates: [], verdict: null, reason: null },
  pantry: { books: [] },
  table: { state: "empty", flagged: false },
  bill: null, error: null,
});

const cut = (s: unknown, n: number) => { const x = String(s ?? ""); return x.length > n ? x.slice(0, n - 1) + "…" : x; };

/** Pure: the same events always give the same world. Never reads the clock or the scene. */
export function applyEvent(prev: World, ev: RunEvent): World {
  const w: World = structuredClone(prev);
  const p = ev.payload;
  const waiterOf = (taskId: string | null) => (taskId ? Object.values(w.waiters).find((x) => x.taskId === taskId) : undefined);
  w.seq = ev.seq;

  switch (ev.type) {
    case "order.received":
      w.question = p.question ?? ""; w.documents = p.documents ?? [];
      w.table.state = "ordered";
      break;
    case "plan.created":
      w.planned = true; w.summary = p.summary ?? "";
      w.tasks = {}; w.taskOrder = [];
      for (const t of p.tasks ?? []) {
        const task: TaskView = { id: t.id, role: t.role, instruction: t.instruction, deps: t.depends_on ?? [], status: "todo", attempt: 0 };
        w.tasks[t.id] = task; w.taskOrder.push(t.id);
      }
      break;
    case "waiter.hired": {
      const id = ev.agent_id as string;
      const v: WaiterView = { id, role: p.role, slot: w.waiterOrder.length, status: "idle", bubble: null, taskId: null };
      w.waiters[id] = v; w.waiterOrder.push(id);
      break;
    }
    case "task.waiting": {
      const t = w.tasks[ev.task_id as string], wt = w.waiters[ev.agent_id as string];
      if (t) t.status = "waiting";
      if (wt) { wt.status = "waiting"; wt.taskId = ev.task_id; wt.bubble = `waiting for ${(p.waiting_on ?? []).join(", ")}`; }
      break;
    }
    case "task.started": {
      const t = w.tasks[ev.task_id as string], wt = w.waiters[ev.agent_id as string];
      if (t) { t.status = "running"; t.attempt = p.attempt ?? 0; }
      if (wt) { wt.status = "working"; wt.taskId = ev.task_id; wt.bubble = cut(`${p.role}: ${p.instruction}`, 44); }
      w.pass.plates = w.pass.plates.filter((id) => id !== ev.task_id);
      if (w.pass.verdict === "rejected") { w.pass.verdict = null; w.pass.reason = null; }
      if (w.manager.at === "pass") w.manager = { at: "desk", status: "idle", bubble: null };
      break;
    }
    case "tool.called":
      break; // a transient walk to a station; nothing persists in the world
    case "knowledge.retrieved": {
      const docs = [...new Set<string>((p.chunks ?? []).map((c: { document: string }) => c.document))];
      for (const d of docs) if (!w.pantry.books.includes(d)) w.pantry.books.push(d);
      break;
    }
    case "task.completed": {
      const t = w.tasks[ev.task_id as string], wt = w.waiters[ev.agent_id as string];
      if (t) t.status = "done";
      if (wt) { wt.status = "idle"; wt.bubble = null; wt.taskId = null; }
      if (!w.pass.plates.includes(ev.task_id as string)) w.pass.plates.push(ev.task_id as string);
      break;
    }
    case "review.passed":
      w.pass.verdict = "passed"; w.pass.reason = null;
      w.manager = { at: "pass", status: "idle", bubble: "Passed" };
      break;
    case "review.rejected": {
      w.pass.verdict = "rejected"; w.pass.reason = p.reason ?? "";
      w.manager = { at: "pass", status: "alarmed", bubble: p.giving_up ? "Giving up: flagged" : `Redo: ${cut(p.reason, 38)}` };
      for (const id of p.retry_tasks ?? []) {
        const t = w.tasks[id];
        if (t) t.status = "todo";
        w.pass.plates = w.pass.plates.filter((x) => x !== id);
        const wt = waiterOf(id) ?? Object.values(w.waiters).find((x) => x.role === t?.role);
        if (wt) { wt.status = "alarmed"; wt.bubble = "Rejected!"; wt.taskId = id; }
      }
      break;
    }
    case "approval.requested":
      w.table.state = "awaiting_approval"; w.table.flagged = !!p.flagged;
      w.manager = { at: "table", status: "carrying", bubble: "Approve?" };
      break;
    case "approval.given":
      w.table.state = "approved";
      w.manager = { at: "table", status: "idle", bubble: "Thank you" };
      break;
    case "order.served":
      w.table.state = "served"; w.table.flagged = !!p.flagged;
      w.manager = { at: "table", status: "celebrating", bubble: "Served!" };
      for (const wt of Object.values(w.waiters)) { wt.status = "celebrating"; wt.bubble = null; wt.taskId = null; }
      w.bill = p.bill ? { tokens: p.bill.tokens, duration_ms: p.bill.duration_ms } : null;
      break;
    case "run.failed":
      w.error = String(p.message ?? "failed"); w.table.state = "failed";
      w.manager = { at: "desk", status: "alarmed", bubble: cut(w.error, 40) };
      for (const wt of Object.values(w.waiters)) { wt.status = "alarmed"; wt.bubble = null; }
      break;
  }
  return w;
}

export const reduceEvents = (events: RunEvent[], from: World = initialWorld()): World =>
  events.reduce(applyEvent, from);

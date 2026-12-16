import type { RunEvent } from "./api";

const PALETTE = [
  "text-sky-600 dark:text-sky-400", "text-emerald-600 dark:text-emerald-400",
  "text-fuchsia-600 dark:text-fuchsia-400", "text-orange-600 dark:text-orange-400",
  "text-cyan-600 dark:text-cyan-400", "text-rose-600 dark:text-rose-400",
  "text-lime-600 dark:text-lime-400", "text-violet-600 dark:text-violet-400",
];

/** manager = amber, the human = grey, waiters get a stable colour from their number. */
export function agentColor(agent: string | null): string {
  if (!agent) return "text-zinc-500";
  if (agent === "manager") return "text-amber-600 dark:text-amber-400";
  if (agent === "user") return "text-zinc-500";
  const n = parseInt(agent.replace(/\D/g, ""), 10) || 0;
  return PALETTE[n % PALETTE.length];
}

export function clock(ts: string, start: string): string {
  const s = Math.max(0, Math.round((Date.parse(ts) - Date.parse(start)) / 1000));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

const cut = (s: unknown, n = 140) => { const x = String(s ?? ""); return x.length > n ? x.slice(0, n) + "…" : x; };

export function summarize(e: RunEvent): string {
  const p = e.payload;
  switch (e.type) {
    case "order.received": return `"${cut(p.question, 100)}" (${(p.documents ?? []).length} documents)`;
    case "plan.created": return `${p.summary} — ${(p.tasks ?? []).map((t: any) => `${t.id}:${t.role}`).join(", ")}${p.fell_back ? ` (manager fell back to ${p.model}: ${cut(p.fallback_reason, 80)})` : ""}`; // eslint-disable-line @typescript-eslint/no-explicit-any
    case "waiter.hired": return `hired as ${p.role}`;
    case "task.started": return `${p.role}${p.attempt ? ` (retry ${p.attempt})` : ""}: ${cut(p.instruction, 110)}`;
    case "tool.called": return `${p.tool}(${cut(JSON.stringify(p.args), 90)})`;
    case "knowledge.retrieved": return `"${cut(p.query, 60)}" → ${(p.chunks ?? []).length} passages from ${[...new Set((p.chunks ?? []).map((c: any) => c.document))].join(", ")}`; // eslint-disable-line @typescript-eslint/no-explicit-any
    case "task.waiting": return `waiting for ${(p.waiting_on ?? []).join(", ")}`;
    case "task.completed": return `${p.role} done in ${((p.duration_ms ?? 0) / 1000).toFixed(1)}s, ${p.tokens} tokens`;
    case "review.passed": return `review passed (attempt ${p.attempt})${p.fell_back ? ` — judged by fallback ${p.model}` : ""}`;
    case "review.rejected": return `REJECTED${p.giving_up ? " (giving up)" : ""}: ${cut(p.reason)}`;
    case "approval.requested": return "answer ready, waiting for approval";
    case "approval.given": return "approved";
    case "order.served": return `served${p.flagged ? " (flagged)" : ""}`;
    case "run.failed": return cut(p.message, 200);
    default: return "";
  }
}

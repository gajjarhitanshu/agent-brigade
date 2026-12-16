export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Pack = { id: string; name: string; goal: string; inputs: string[] };

export type RunEvent = {
  run_id: string;
  seq: number;
  type: string;
  agent_id: string | null;
  task_id: string | null;
  payload: Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  ts: string;
};

export const EVENT_TYPES = [
  "order.received", "plan.created", "waiter.hired", "task.started", "tool.called",
  "knowledge.retrieved", "task.waiting", "task.completed", "review.passed", "review.rejected",
  "approval.requested", "approval.given", "order.served", "run.failed",
] as const;

export const TERMINAL = new Set(["order.served", "run.failed"]);

async function ok(r: Response) {
  if (!r.ok) {
    let detail = r.statusText;
    try { detail = (await r.json()).detail ?? detail; } catch {}
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return r.json();
}

export const getPacks = (): Promise<Pack[]> => fetch(`${API}/packs`).then(ok);
export const getRun = (id: string) => fetch(`${API}/runs/${id}`).then(ok);
export const approveRun = (id: string) => fetch(`${API}/runs/${id}/approve`, { method: "POST" }).then(ok);

export async function placeOrder(packId: string, question: string, files: File[]): Promise<string> {
  const ids: string[] = [];
  for (const f of files) {
    const body = new FormData();
    body.append("file", f);
    ids.push((await fetch(`${API}/documents`, { method: "POST", body }).then(ok)).id);
  }
  const run = await fetch(`${API}/runs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ pack_id: packId, question, document_ids: ids }),
  }).then(ok);
  return run.id;
}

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

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

async function ok(r: Response) {
  if (!r.ok) {
    let detail = r.statusText;
    try { detail = (await r.json()).detail ?? detail; } catch {}
    throw new ApiError(typeof detail === "string" ? detail : JSON.stringify(detail), r.status);
  }
  return r.json();
}

/** Every API call sends the session cookie and the header that marks it as coming from our own page (CSRF defence). */
const call = (path: string, init: RequestInit = {}) =>
  fetch(`${API}${path}`, { ...init, credentials: "include", headers: { "X-Requested-With": "web", ...init.headers } }).then(ok);

export const getMe = () => call("/auth/me");
export const login = (password: string) =>
  call("/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password }) });
export const logout = () => call("/auth/logout", { method: "POST" });
export const getPacks = (): Promise<Pack[]> => call("/packs");
export const getRun = (id: string) => call(`/runs/${id}`);

export type Usage = {
  day: string; tokens_used: number; token_budget: number; orders_today: number; order_limit: number;
  running: number; queued: number; max_concurrent: number; resets_in_seconds: number; refusal: string | null;
};
export const getUsage = (): Promise<Usage> => call("/usage");
export const approveRun = (id: string) => call(`/runs/${id}/approve`, { method: "POST" });
export const eventsUrl = (id: string) => `${API}/runs/${id}/events`;

export async function placeOrder(packId: string, question: string, files: File[]): Promise<string> {
  const ids: string[] = [];
  for (const f of files) {
    const body = new FormData();
    body.append("file", f);
    ids.push((await call("/documents", { method: "POST", body })).id);
  }
  const run = await call("/runs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ pack_id: packId, question, document_ids: ids }),
  });
  return run.id;
}

import type { Usage } from "./api";

/** "1.2M" / "340k" / "950": short token counts for the usage line. */
export function short(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(n >= 10_000_000 ? 0 : 1).replace(/\.0$/, "")}M`;
  if (n >= 1_000) return `${Math.round(n / 1_000)}k`;
  return String(n);
}

/** What the order form shows: allowance used, and what is running or waiting right now. */
export function usageParts(u: Usage): { tokens: string; orders: string; running: number; waiting: number } {
  return { tokens: `${short(u.tokens_used)} / ${short(u.token_budget)}`, orders: `${u.orders_today} / ${u.order_limit}`, running: u.running, waiting: u.queued };
}

/** Banner text for an order that is waiting for its turn; null when it is running or finished. */
export function waitingText(status: string, ahead: number, words: { waiting: string; one: string; many: string; starting: string }): string | null {
  if (status !== "queued") return null;
  if (ahead <= 0) return words.starting;
  return `${words.waiting}: ${ahead} ${ahead === 1 ? words.one : words.many}`;
}

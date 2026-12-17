import { describe, expect, it } from "vitest";
import type { Usage } from "./api";
import { short, usageParts, waitingText } from "./usage";

const W = { waiting: "Waiting in line", one: "order ahead of yours", many: "orders ahead of yours", starting: "Starting now…" };
const U: Usage = { day: "2026-12-17", tokens_used: 340_000, token_budget: 2_000_000, orders_today: 3, order_limit: 50, running: 1, queued: 2, max_concurrent: 1, resets_in_seconds: 100, refusal: null };

describe("short", () => {
  it.each([[0, "0"], [950, "950"], [1_000, "1k"], [340_000, "340k"], [1_200_000, "1.2M"], [2_000_000, "2M"], [12_345_678, "12M"]])("%i -> %s", (n, s) => expect(short(n)).toBe(s));
});
describe("usageParts", () => {
  it("formats allowance used and queue state", () => {
    expect(usageParts(U)).toEqual({ tokens: "340k / 2M", orders: "3 / 50", running: 1, waiting: 2 });
  });
});
describe("waitingText", () => {
  it("says how many orders are ahead, with correct singular and plural", () => {
    expect(waitingText("queued", 1, W)).toBe("Waiting in line: 1 order ahead of yours");
    expect(waitingText("queued", 3, W)).toBe("Waiting in line: 3 orders ahead of yours");
  });
  it("says starting when a slot is free, and nothing once the order is running or done", () => {
    expect(waitingText("queued", 0, W)).toBe("Starting now…");
    for (const status of ["running", "awaiting_approval", "served", "failed"]) expect(waitingText(status, 2, W)).toBeNull();
  });
});

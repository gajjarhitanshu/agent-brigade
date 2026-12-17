import { describe, expect, it } from "vitest";
import { FAILED_RUN, FIXTURES } from "./fixtures";
import { applyEvent, initialWorld, reduceEvents } from "./world";

describe.each(Object.entries(FIXTURES))("world from real run: %s", (_name, events) => {
  it("ends served, every waiter celebrating, every task done, with a bill", () => {
    const w = reduceEvents(events);
    expect(w.table.state).toBe("served");
    expect(w.manager).toMatchObject({ at: "table", status: "celebrating" });
    expect(Object.values(w.waiters).every((x) => x.status === "celebrating")).toBe(true);
    expect(Object.values(w.tasks).every((t) => t.status === "done")).toBe(true);
    expect(w.bill?.tokens).toBeGreaterThan(0);
    expect(w.seq).toBe(events[events.length - 1].seq);
  });

  it("is deterministic and incremental application equals batch application", () => {
    const a = reduceEvents(events), b = reduceEvents(events);
    let inc = initialWorld();
    for (const e of events) inc = applyEvent(inc, e);
    expect(a).toEqual(b);
    expect(inc).toEqual(a);
  });

  it("never mutates the previous world", () => {
    let w = initialWorld();
    for (const e of events) {
      const frozen = JSON.stringify(w);
      const next = applyEvent(w, e);
      expect(JSON.stringify(w)).toBe(frozen);
      w = next;
    }
  });

  it("only places waiters in distinct slots in hire order", () => {
    const w = reduceEvents(events);
    expect(w.waiterOrder.map((id) => w.waiters[id].slot)).toEqual(w.waiterOrder.map((_, i) => i));
  });
});

describe("review rejection and retry (real run)", () => {
  const events = FIXTURES.reject_retry;
  const at = (type: string, nth = 0) => events.findIndex((e, i) => e.type === type && events.slice(0, i).filter((x) => x.type === type).length === nth);

  it("rejection puts the manager at the pass, alarmed, and clears the retried plate", () => {
    const i = at("review.rejected");
    const before = reduceEvents(events.slice(0, i));
    const after = reduceEvents(events.slice(0, i + 1));
    const retried: string[] = events[i].payload.retry_tasks;
    expect(after.pass.verdict).toBe("rejected");
    expect(after.manager).toMatchObject({ at: "pass", status: "alarmed" });
    for (const t of retried) {
      expect(before.pass.plates).toContain(t);
      expect(after.pass.plates).not.toContain(t);
      expect(after.tasks[t].status).toBe("todo");
    }
  });

  it("restarting the task clears the verdict and sends the manager back to the desk", () => {
    const i = at("review.rejected");
    const j = events.findIndex((e, k) => k > i && e.type === "task.started");
    const w = reduceEvents(events.slice(0, j + 1));
    expect(w.pass.verdict).toBeNull();
    expect(w.manager.at).toBe("desk");
    expect(w.tasks[events[j].task_id as string]).toMatchObject({ status: "running", attempt: 1 });
  });
});

describe("parallel work (real run)", () => {
  it("two tasks are running at the same moment", () => {
    const events = FIXTURES.parallel_two_rejections;
    const second = events.findIndex((e, i) => e.type === "task.started" && events.slice(0, i).some((x) => x.type === "task.started"));
    const w = reduceEvents(events.slice(0, second + 1));
    expect(Object.values(w.tasks).filter((t) => t.status === "running").length).toBe(2);
  });
});

describe("pantry and failure", () => {
  it("retrieval puts each source document on the pantry shelf once", () => {
    const w = reduceEvents(FIXTURES.clean_three_waiters);
    expect(w.pantry.books).toEqual(["harbor_annual_report.pdf"]);
  });

  it("a failed run alarms everyone and keeps the message", () => {
    const w = reduceEvents(FAILED_RUN());
    expect(w.table.state).toBe("failed");
    expect(w.error).toContain("quota");
    expect(w.manager.status).toBe("alarmed");
    expect(Object.values(w.waiters)[0].status).toBe("alarmed");
  });
});

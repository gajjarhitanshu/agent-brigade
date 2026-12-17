import { describe, expect, it } from "vitest";
import { beatsDuration, beatsFor } from "./choreography";
import { FAILED_RUN, FIXTURES } from "./fixtures";
import { H, W } from "./layout";
import type { Beat, Pt } from "./types";
import { applyEvent, initialWorld } from "./world";

const flat = (beats: Beat[]): Beat[] => beats.flatMap((b) => (b.k === "group" ? flat(b.beats) : [b]));
const points = (b: Beat): Pt[] => (b.k === "move" ? [b.to] : b.k === "spawn" ? [b.at] : b.k === "fly" ? [b.from, b.to] : []);

const runs = { ...FIXTURES, failed: FAILED_RUN() } as Record<string, typeof FIXTURES[string]>;

describe.each(Object.entries(runs))("choreography for %s", (_n, events) => {
  const steps = (() => {
    let w = initialWorld();
    return events.map((e) => { const before = w; w = applyEvent(w, e); return { e, before, after: w, beats: beatsFor(e, before, w) }; });
  })();

  it("only animates actors that exist (the manager or a hired waiter)", () => {
    for (const s of steps) for (const b of flat(s.beats)) {
      if ("actor" in b) expect(b.actor === "manager" || !!s.after.waiters[b.actor]).toBe(true);
    }
  });

  it("keeps every position on the canvas, except the doorway where waiters enter", () => {
    for (const s of steps) for (const b of flat(s.beats)) for (const p of points(b)) {
      expect(p.x).toBeGreaterThanOrEqual(b.k === "spawn" ? -80 : 0);
      expect(p.x).toBeLessThanOrEqual(W);
      expect(p.y).toBeGreaterThanOrEqual(0);
      expect(p.y).toBeLessThanOrEqual(H);
    }
  });

  it("each event takes a sensible time (under 5 s at 1x)", () => {
    for (const s of steps) expect(beatsDuration(s.beats)).toBeLessThan(5000);
  });

  it("is pure: calling twice gives the same beats and leaves worlds untouched", () => {
    for (const s of steps) {
      const frozen = JSON.stringify([s.before, s.after]);
      expect(beatsFor(s.e, s.before, s.after)).toEqual(s.beats);
      expect(JSON.stringify([s.before, s.after])).toBe(frozen);
    }
  });
});

describe("event to animation mapping", () => {
  const steps = (() => {
    let w = initialWorld();
    return FIXTURES.clean_three_waiters.map((e) => { const before = w; w = applyEvent(w, e); return { e, before, after: w, beats: beatsFor(e, before, w) }; });
  })();
  const first = (type: string) => steps.find((s) => s.e.type === type)!;

  it("a hired waiter walks in from the door to a slot", () => {
    const b = flat(first("waiter.hired").beats);
    expect(b[0].k).toBe("spawn");
    expect(b[1]).toMatchObject({ k: "move", actor: "waiter-1" });
  });

  it("kb_search sends the waiter to the search desk and back", () => {
    const s = steps.find((x) => x.e.type === "tool.called" && x.e.payload.tool === "kb_search")!;
    const moves = flat(s.beats).filter((b) => b.k === "move") as Extract<Beat, { k: "move" }>[];
    expect(moves[0].to.x).toBeGreaterThan(800);   // pantry side
    expect(moves[1].to.x).toBeLessThan(400);      // back at the waiter line
  });

  it("knowledge.retrieved pulls a book labelled with the source document", () => {
    const s = first("knowledge.retrieved");
    expect(flat(s.beats)).toContainEqual({ k: "item", actor: s.e.agent_id, item: "harbor_annual_report.pdf" });
  });

  it("task.completed carries a plate to the pass", () => {
    const b = flat(first("task.completed").beats);
    expect(b[0]).toMatchObject({ k: "item", item: "plate" });
    expect(b.find((x) => x.k === "move")).toMatchObject({ to: { y: 298 } });
  });

  it("served makes the manager and every waiter celebrate together", () => {
    const g = first("order.served").beats.find((b) => b.k === "group") as Extract<Beat, { k: "group" }>;
    const celebrating = g.beats.filter((b) => b.k === "state" && b.s === "celebrating").map((b) => (b as { actor: string }).actor);
    expect(celebrating).toEqual(expect.arrayContaining(["manager", "waiter-1", "waiter-2", "waiter-3"]));
  });

  it("a rejection raises the alarm at the pass for the redone tasks", () => {
    let w = initialWorld(); let found: Beat[] = [];
    for (const e of FIXTURES.reject_retry) { const b = w; w = applyEvent(w, e); if (e.type === "review.rejected") found = beatsFor(e, b, w); }
    const g = found.find((x) => x.k === "group") as Extract<Beat, { k: "group" }>;
    expect(g.beats).toContainEqual(expect.objectContaining({ k: "flash", zone: "pass", color: 0xeb5757 }));
    expect(g.beats.some((b) => b.k === "state" && b.actor !== "manager" && b.s === "alarmed")).toBe(true);
  });
});

describe("stations", () => {
  it("date_calc walks to the Calendar; unknown tools to the generic station", async () => {
    const { stationFor } = await import("./layout");
    expect(stationFor("date_calc").label).toBe("Calendar");
    expect(stationFor("web_fetch").label).toBe("Station");
    expect(stationFor("kb_search").label).toBe("Search desk");
  });
});

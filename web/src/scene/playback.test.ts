import { describe, expect, it, vi } from "vitest";
import type { RunEvent } from "@/lib/api";
import { FIXTURES } from "./fixtures";
import { createPlayback, speedFor, type PlaybackHooks } from "./playback";
import { applyEvent, initialWorld, reduceEvents } from "./world";
import type { World } from "./types";

const ev = (seq: number): RunEvent => ({ run_id: "r", seq, type: "tool.called", agent_id: "waiter-1", task_id: "t1", payload: {}, ts: "" });
const seqs = (n: number) => Array.from({ length: n }, (_, i) => ev(i + 1));

/** Fake scene: play() waits until the test calls release(); records everything. */
function fakeHooks() {
  const log: string[] = [];
  const speeds: number[] = [];
  let release: (() => void) | null = null;
  let active = 0, maxActive = 0;
  const hooks: PlaybackHooks = {
    play: (e, speed) => new Promise<void>((resolve) => {
      active++; maxActive = Math.max(maxActive, active); speeds.push(speed); log.push(`play ${e.seq}`);
      release = () => { active--; resolve(); };
    }),
    snap: (events) => log.push(`snap ${events.map((e) => e.seq).join(",")}`),
    cancel: () => { log.push("cancel"); if (release) { const r = release; release = null; r(); } },
    reset: () => log.push("reset"),
  };
  return { hooks, log, speeds, step: () => release?.(), get maxActive() { return maxActive; } };
}
const settle = () => new Promise((r) => setTimeout(r, 0));

describe("speedFor", () => {
  it("plays at 1x when keeping up and 2-4x when behind", () => {
    expect([0, 1, 2].map(speedFor)).toEqual([1, 1, 1]);
    expect([3, 7].map(speedFor)).toEqual([2, 2]);
    expect([8, 19].map(speedFor)).toEqual([3, 3]);
    expect([20, 100].map(speedFor)).toEqual([4, 4]);
  });
});

describe("playback queue", () => {
  it("plays strictly in seq order, one at a time, even if enqueued out of order", async () => {
    const f = fakeHooks(); const a = createPlayback(f.hooks); a.start();
    a.send({ type: "ENQUEUE", events: [ev(3), ev(1), ev(2)] });
    for (let i = 0; i < 3; i++) { await settle(); f.step(); }
    await settle();
    expect(f.log).toEqual(["play 1", "play 2", "play 3"]);
    expect(f.maxActive).toBe(1);
    expect(a.getSnapshot().context.applied).toBe(3);
    expect(a.getSnapshot().value).toBe("idle");
  });

  it("ignores duplicates and events it has already accepted (SSE reconnects replay everything)", async () => {
    const f = fakeHooks(); const a = createPlayback(f.hooks); a.start();
    a.send({ type: "ENQUEUE", events: seqs(2) });
    await settle(); f.step(); await settle(); f.step(); await settle();
    a.send({ type: "ENQUEUE", events: seqs(4) }); // reconnect: 1..4 again
    await settle(); f.step(); await settle(); f.step(); await settle();
    expect(f.log).toEqual(["play 1", "play 2", "play 3", "play 4"]);
  });

  it("catches up at higher speed when behind, and returns to 1x when caught up", async () => {
    const f = fakeHooks(); const a = createPlayback(f.hooks); a.start();
    a.send({ type: "ENQUEUE", events: seqs(25) });
    for (let i = 0; i < 25; i++) { await settle(); f.step(); }
    await settle();
    expect(f.speeds[0]).toBe(4);
    expect(f.speeds.at(-1)).toBe(1);
    expect(f.speeds.every((s, i) => i === 0 || s <= f.speeds[i - 1])).toBe(true); // only slows down as the backlog drains
  });

  it("skip-to-now cancels the running animation and snaps the rest in order", async () => {
    const f = fakeHooks(); const a = createPlayback(f.hooks); a.start();
    a.send({ type: "ENQUEUE", events: seqs(5) });
    await settle(); f.step(); await settle();              // 1 done, 2 running
    a.send({ type: "SKIP" }); await settle(); await settle();
    expect(f.log).toEqual(["play 1", "play 2", "cancel", "snap 2,3,4,5"]);
    expect(a.getSnapshot().context.applied).toBe(5);
    expect(a.getSnapshot().value).toBe("idle");
    a.send({ type: "ENQUEUE", events: [ev(6)] }); await settle();
    expect(f.log.at(-1)).toBe("play 6");                    // live events keep animating after a skip
  });

  it("reduced motion never animates: every event is applied instantly, in order", async () => {
    const f = fakeHooks(); const a = createPlayback(f.hooks, true); a.start();
    a.send({ type: "ENQUEUE", events: seqs(3) }); await settle(); await settle(); await settle();
    expect(f.log).toEqual(["snap 1", "snap 2", "snap 3"]);
  });

  it("replay resets the restaurant and plays the whole run again", async () => {
    const f = fakeHooks(); const a = createPlayback(f.hooks); a.start();
    a.send({ type: "ENQUEUE", events: seqs(2) });
    await settle(); f.step(); await settle(); f.step(); await settle();
    a.send({ type: "RESET", events: seqs(2) });
    await settle(); f.step(); await settle(); f.step(); await settle();
    expect(f.log).toEqual(["play 1", "play 2", "cancel", "reset", "play 1", "play 2"]);
  });
});

/** A hooks implementation that mirrors what the real scene does to the world. */
function worldHooks() {
  let world: World = initialWorld();
  let epoch = 0;
  const seen: number[] = [];
  const hooks: PlaybackHooks = {
    play: async (e) => { const mine = epoch; await settle(); if (mine !== epoch) return; world = applyEvent(world, e); seen.push(e.seq); },
    snap: (events) => { for (const e of events) { world = applyEvent(world, e); seen.push(e.seq); } },
    cancel: () => { epoch++; },
    reset: () => { world = initialWorld(); seen.length = 0; },
  };
  return { hooks, world: () => world, seen };
}
const idle = (a: ReturnType<typeof createPlayback>) => vi.waitFor(() => expect(a.getSnapshot().value).toBe("idle"));

describe.each(Object.entries(FIXTURES))("a stored run replays exactly: %s", (_n, events) => {
  const expected = reduceEvents(events);

  it("animated playback ends in exactly the pure world", async () => {
    const h = worldHooks(); const a = createPlayback(h.hooks); a.start();
    a.send({ type: "ENQUEUE", events });
    await vi.waitFor(() => expect(a.getSnapshot().context.applied).toBe(events.length), { timeout: 5000 });
    expect(h.world()).toEqual(expected);
    expect(h.seen).toEqual(events.map((e) => e.seq));
  });

  it("live arrival (one event at a time) ends in the same world", async () => {
    const h = worldHooks(); const a = createPlayback(h.hooks); a.start();
    for (const e of events) { a.send({ type: "ENQUEUE", events: [e] }); await settle(); }
    await vi.waitFor(() => expect(a.getSnapshot().context.applied).toBe(events.length), { timeout: 5000 });
    expect(h.world()).toEqual(expected);
  });

  it("skipping to now at any point ends in the same world", async () => {
    for (const cut of [0, 1, Math.floor(events.length / 2), events.length - 1]) {
      const h = worldHooks(); const a = createPlayback(h.hooks); a.start();
      a.send({ type: "ENQUEUE", events });
      for (let i = 0; i < cut; i++) await settle();
      a.send({ type: "SKIP" }); await idle(a);
      await settle(); await settle();                       // let any stale animation timers fire
      expect(h.world()).toEqual(expected);
      expect(new Set(h.seen).size).toBe(h.seen.length); // nothing applied twice
    }
  });

  it("replaying twice gives the same world each time", async () => {
    const h = worldHooks(); const a = createPlayback(h.hooks); a.start();
    a.send({ type: "ENQUEUE", events });
    await vi.waitFor(() => expect(a.getSnapshot().context.applied).toBe(events.length), { timeout: 5000 });
    for (let round = 0; round < 2; round++) {
      a.send({ type: "RESET", events });
      await vi.waitFor(() => expect(a.getSnapshot().context.applied).toBe(events.length), { timeout: 5000 });
      expect(h.world()).toEqual(expected);
    }
  });
});

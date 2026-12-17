import type { RunEvent } from "@/lib/api";
import { DESK, BOARD, DOOR, MANAGER_AT, SHELF, TABLE, plateStand, slotPos, stationFor } from "./layout";
import type { Beat, World } from "./types";

const AMBER = 0xf2c94c, GREEN = 0x27ae60, RED = 0xeb5757, BLUE = 0x2f80ed;
const everyone = (w: World, s: "celebrating" | "alarmed", ms: number): Beat[] =>
  Object.keys(w.waiters).map((id) => ({ k: "state", actor: id, s, ms }));

/**
 * Event -> animation. Purely cosmetic: after the beats the scene snaps to the canonical state of `after`,
 * so animation can never change what the world looks like once the event has played.
 */
export function beatsFor(ev: RunEvent, before: World, after: World): Beat[] {
  const p = ev.payload;
  const a = ev.agent_id ?? "";
  const home = (id: string) => slotPos(after.waiters[id]?.slot ?? before.waiters[id]?.slot ?? 0);
  const exists = (id: string) => !!after.waiters[id];

  switch (ev.type) {
    case "order.received":
      return [{ k: "flash", zone: "table", color: AMBER, ms: 500 },
              { k: "fly", from: TABLE, to: DESK, label: "Order", ms: 800 },
              { k: "say", actor: "manager", text: "New order!", ms: 600 }];
    case "plan.created":
      return [{ k: "state", actor: "manager", s: "thinking", ms: 700 }, { k: "flash", zone: "board", color: BLUE, ms: 600 }];
    case "waiter.hired": {
      const to = slotPos(after.waiters[a]?.slot ?? 0);
      return [{ k: "spawn", actor: a, at: { x: DOOR.x, y: to.y } }, { k: "move", actor: a, to, ms: 900 }];
    }
    case "task.waiting":
      return exists(a) ? [{ k: "state", actor: a, s: "waiting", ms: 500 }] : [];
    case "task.started":
      return exists(a) ? [{ k: "fly", from: { x: BOARD.x + BOARD.w / 2, y: BOARD.y + BOARD.h }, to: home(a), label: ev.task_id ?? "", ms: 650 },
                          { k: "state", actor: a, s: "thinking", ms: 400 }] : [];
    case "tool.called": {
      if (!exists(a)) return [];
      const st = stationFor(String(p.tool));
      return [{ k: "move", actor: a, to: { x: st.x, y: st.y + 28 }, ms: 600 },
              { k: "state", actor: a, s: "usingStation", ms: 700 },
              { k: "move", actor: a, to: home(a), ms: 600 }];
    }
    case "knowledge.retrieved": {
      if (!exists(a)) return [];
      const doc = String((p.chunks?.[0]?.document) ?? "book");
      return [{ k: "move", actor: a, to: { x: SHELF.x, y: SHELF.y + 30 }, ms: 800 },
              { k: "item", actor: a, item: doc },
              { k: "state", actor: a, s: "usingStation", ms: 600 },
              { k: "move", actor: a, to: home(a), ms: 800 },
              { k: "item", actor: a, item: null }];
    }
    case "task.completed": {
      if (!exists(a)) return [];
      const k = Math.max(0, after.pass.plates.indexOf(ev.task_id ?? ""));
      return [{ k: "item", actor: a, item: "plate" },
              { k: "move", actor: a, to: plateStand(k), ms: 800 },
              { k: "item", actor: a, item: null },
              { k: "flash", zone: "pass", color: AMBER, ms: 300 },
              { k: "move", actor: a, to: home(a), ms: 700 }];
    }
    case "review.passed":
      return [{ k: "move", actor: "manager", to: MANAGER_AT.pass, ms: 900 },
              { k: "flash", zone: "pass", color: GREEN, ms: 700 },
              { k: "state", actor: "manager", s: "celebrating", ms: 500 }];
    case "review.rejected": {
      const redo: Beat[] = (p.retry_tasks ?? []).map((id: string) => {
        const w = Object.values(after.waiters).find((x) => x.taskId === id);
        return w ? { k: "state", actor: w.id, s: "alarmed", ms: 700 } as Beat : { k: "wait", ms: 0 } as Beat;
      });
      return [{ k: "move", actor: "manager", to: MANAGER_AT.pass, ms: 900 },
              { k: "group", beats: [{ k: "flash", zone: "pass", color: RED, ms: 800 },
                                    { k: "state", actor: "manager", s: "alarmed", ms: 800 }, ...redo] }];
    }
    case "approval.requested":
      return [{ k: "item", actor: "manager", item: "dish" },
              { k: "move", actor: "manager", to: MANAGER_AT.table, ms: 1300 },
              { k: "flash", zone: "table", color: AMBER, ms: 600 }];
    case "approval.given":
      return [{ k: "flash", zone: "table", color: GREEN, ms: 600 }, { k: "say", actor: "manager", text: "Thank you", ms: 500 }];
    case "order.served":
      return [{ k: "item", actor: "manager", item: null },
              { k: "flash", zone: "table", color: GREEN, ms: 500 },
              { k: "group", beats: [{ k: "state", actor: "manager", s: "celebrating", ms: 1400 }, ...everyone(after, "celebrating", 1400)] }];
    case "run.failed":
      return [{ k: "group", beats: [{ k: "flash", zone: "kitchen", color: RED, ms: 900 },
                                    { k: "state", actor: "manager", s: "alarmed", ms: 900 }, ...everyone(after, "alarmed", 900)] }];
    default:
      return [];
  }
}

/** Sum of beat durations (group = longest child). Used to budget playback and in tests. */
export function beatsDuration(beats: Beat[]): number {
  return beats.reduce((t, b) => t + (b.k === "group" ? Math.max(0, ...b.beats.map((x) => beatsDuration([x])))
    : b.k === "spawn" || b.k === "item" ? 0 : b.ms), 0);
}

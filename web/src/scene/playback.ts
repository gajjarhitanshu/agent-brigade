import { assign, createActor, fromPromise, setup } from "xstate";
import type { RunEvent } from "@/lib/api";

/** What the machine needs from the outside world (the scene in the app, fakes in tests). */
export interface PlaybackHooks {
  /** Animate one event. Resolves when done, or early if cancelled. After cancel() it must change nothing:
   *  the machine applies the interrupted event through snap(), so a late side effect would apply it twice. */
  play(ev: RunEvent, speed: number): Promise<void>;
  /** Apply events instantly, no animation, in order. */
  snap(events: RunEvent[]): void;
  /** Stop whatever animation is running right now. */
  cancel(): void;
  /** Back to an empty restaurant (for replay). */
  reset(): void;
}

/** Catch-up: the further behind we are, the faster we play (2-4x), so a reloaded page never lags the backend. */
export function speedFor(backlog: number): number {
  if (backlog >= 20) return 4;
  if (backlog >= 8) return 3;
  if (backlog >= 3) return 2;
  return 1;
}

interface Ctx {
  hooks: PlaybackHooks;
  queue: RunEvent[];
  current: RunEvent | null;
  applied: number;   // seq of the last event fully shown
  seen: number;      // highest seq ever accepted (dedupe)
  speed: number;
  reduced: boolean;
}
type Ev =
  | { type: "ENQUEUE"; events: RunEvent[] }
  | { type: "SKIP" }
  | { type: "RESET"; events: RunEvent[] }
  | { type: "SET_REDUCED"; value: boolean };

const accept = (ctx: Ctx, events: RunEvent[]) =>
  [...events].filter((e) => e.seq > ctx.seen).sort((a, b) => a.seq - b.seq)
    .filter((e, i, arr) => i === 0 || e.seq !== arr[i - 1].seq);

export const playbackMachine = setup({
  types: { context: {} as Ctx, events: {} as Ev, input: {} as { hooks: PlaybackHooks; reduced?: boolean } },
  actors: {
    animate: fromPromise(async ({ input }: { input: { hooks: PlaybackHooks; ev: RunEvent; speed: number; reduced: boolean } }) => {
      if (input.reduced) input.hooks.snap([input.ev]);
      else await input.hooks.play(input.ev, input.speed);
    }),
  },
  actions: {
    enqueue: assign(({ context, event }) => {
      if (event.type !== "ENQUEUE") return {};
      const fresh = accept(context, event.events);
      return fresh.length ? { queue: [...context.queue, ...fresh], seen: fresh[fresh.length - 1].seq } : {};
    }),
    takeNext: assign(({ context }) => {
      const [next, ...rest] = context.queue;
      return { current: next, queue: rest, speed: speedFor(rest.length + 1) };
    }),
    finish: assign(({ context }) => ({ applied: context.current?.seq ?? context.applied, current: null })),
    skipAll: assign(({ context }) => {
      const pending = [...(context.current ? [context.current] : []), ...context.queue];
      context.hooks.cancel();
      context.hooks.snap(pending);
      return { queue: [], current: null, applied: pending.length ? pending[pending.length - 1].seq : context.applied };
    }),
    restart: assign(({ context, event }) => {
      context.hooks.cancel();
      context.hooks.reset();
      const events = event.type === "RESET" ? [...event.events].sort((a, b) => a.seq - b.seq) : [];
      return { queue: events, current: null, applied: 0, seen: events.length ? events[events.length - 1].seq : 0 };
    }),
    setReduced: assign(({ event }) => (event.type === "SET_REDUCED" ? { reduced: event.value } : {})),
  },
  guards: { hasQueue: ({ context }) => context.queue.length > 0 },
}).createMachine({
  id: "playback",
  context: ({ input }) => ({ hooks: input.hooks, queue: [], current: null, applied: 0, seen: 0, speed: 1, reduced: !!input.reduced }),
  initial: "idle",
  on: {
    ENQUEUE: { actions: "enqueue" },
    SET_REDUCED: { actions: "setReduced" },
    SKIP: { target: ".idle", reenter: true, actions: "skipAll" },
    RESET: { target: ".idle", reenter: true, actions: "restart" },
  },
  states: {
    idle: { always: { guard: "hasQueue", target: "playing" } },
    playing: {
      entry: "takeNext",
      invoke: {
        src: "animate",
        input: ({ context }) => ({ hooks: context.hooks, ev: context.current as RunEvent, speed: context.speed, reduced: context.reduced }),
        onDone: { target: "idle", actions: "finish" },
        onError: { target: "idle", actions: "finish" },
      },
    },
  },
});

export const createPlayback = (hooks: PlaybackHooks, reduced = false) =>
  createActor(playbackMachine, { input: { hooks, reduced } });

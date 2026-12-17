"use client";

import { Application } from "@pixi/react";
import type { Application as PixiApp } from "pixi.js";
import { useCallback, useEffect, useRef, useState } from "react";
import type { RunEvent } from "@/lib/api";
import { createPlayback, type PlaybackHooks } from "@/scene/playback";
import { SceneController } from "@/scene/scene";
import { H, W } from "@/scene/layout";
import type { World } from "@/scene/types";
import { applyEvent, initialWorld, reduceEvents } from "@/scene/world";

export interface SceneStatus { applied: number; backlog: number; speed: number; playing: boolean }
export interface SceneControls { skip(): void; replay(): void }

interface Props {
  events: RunEvent[];
  reducedMotion: boolean;
  selectedId: string | null;
  onSelect(id: string | null): void;
  onWorld(world: World): void;
  onStatus(s: SceneStatus): void;
  controlsRef: { current: SceneControls | null };
}

/** The restaurant. Everything it shows comes from `events`; nothing moves unless an event says so. */
export default function SceneCanvas({ events, reducedMotion, selectedId, onSelect, onWorld, onStatus, controlsRef }: Props) {
  const scene = useRef<SceneController | null>(null);
  const actor = useRef<ReturnType<typeof createPlayback> | null>(null);
  const world = useRef<World>(initialWorld());
  const epoch = useRef(0);
  const eventsRef = useRef(events);
  const reducedRef = useRef(reducedMotion);
  const [ready, setReady] = useState(false);
  const [dbg, setDbg] = useState<SceneStatus>({ applied: 0, backlog: 0, speed: 1, playing: false });
  const [actors, setActors] = useState("{}");   // where every character stands: lets tests compare replay, live and skip
  const cb = useRef({ onSelect, onWorld, onStatus });
  // Keep the latest props reachable from the long-lived Pixi/XState callbacks (refs may only change in effects).
  useEffect(() => {
    eventsRef.current = events;
    reducedRef.current = reducedMotion;
    cb.current = { onSelect, onWorld, onStatus };
  });

  const onInit = useCallback((app: PixiApp) => {
    const sc = new SceneController(app, { onSelect: (id) => cb.current.onSelect(id) });
    scene.current = sc;
    const hooks: PlaybackHooks = {
      async play(ev, speed) {
        const mine = epoch.current;
        const before = world.current, after = applyEvent(before, ev);
        await sc.play(ev, before, after, speed);
        if (mine !== epoch.current) return;      // cancelled: the skip/reset path owns the world now
        world.current = after; cb.current.onWorld(after);
      },
      snap(evs) {
        world.current = reduceEvents(evs, world.current);
        sc.settle(world.current); cb.current.onWorld(world.current);
      },
      cancel() { epoch.current++; sc.cancel(); },
      reset() { epoch.current++; world.current = initialWorld(); sc.reset(); cb.current.onWorld(world.current); },
    };
    const a = createPlayback(hooks, reducedRef.current);
    a.subscribe((snap) => {
      const s = { applied: snap.context.applied, backlog: snap.context.queue.length + (snap.value === "playing" ? 1 : 0),
                  speed: snap.context.speed, playing: snap.value === "playing" };
      setDbg(s); cb.current.onStatus(s);
      if (!s.playing) setActors(JSON.stringify(sc.snapshot()));
    });
    a.start();
    actor.current = a;
    controlsRef.current = {
      skip: () => a.send({ type: "SKIP" }),
      replay: () => a.send({ type: "RESET", events: eventsRef.current }),
    };
    sc.setMotion(!reducedRef.current);
    setReady(true);
  }, [controlsRef]);

  useEffect(() => () => { actor.current?.stop(); scene.current?.destroy(); controlsRef.current = null; }, [controlsRef]);

  useEffect(() => { if (ready) actor.current?.send({ type: "ENQUEUE", events }); }, [ready, events]);
  useEffect(() => { if (ready) { scene.current?.setMotion(!reducedMotion); actor.current?.send({ type: "SET_REDUCED", value: reducedMotion }); } }, [ready, reducedMotion]);
  useEffect(() => { scene.current?.highlight(selectedId); }, [selectedId, ready]);

  return (
    <div data-testid="scene" data-applied={dbg.applied} data-backlog={dbg.backlog} data-speed={dbg.speed}
      data-playing={dbg.playing} data-actors={actors} className="w-full overflow-hidden rounded-lg border border-zinc-300 dark:border-zinc-700"
      style={{ aspectRatio: `${W} / ${H}` }}>
      <Application width={W} height={H} background={0xefe9df} antialias resolution={typeof window === "undefined" ? 1 : Math.min(2, window.devicePixelRatio)}
        autoDensity onInit={onInit} className="scene-canvas" />
    </div>
  );
}

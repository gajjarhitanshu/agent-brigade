"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import dynamic from "next/dynamic";
import { Suspense, useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { AuthGate, LogoutButton } from "@/components/AuthGate";
import { ApiError, EVENT_TYPES, TERMINAL, approveRun, eventsUrl, getMe, getRun, type RunEvent } from "@/lib/api";
import { waitingText } from "@/lib/usage";
import { agentColor } from "@/lib/timeline";
import type { Source } from "@/lib/citations";
import { AgentPanel } from "@/components/AgentPanel";
import { Answer } from "@/components/Answer";
import type { SceneControls, SceneStatus } from "@/components/SceneCanvas";
import { Timeline } from "@/components/Timeline";
import { initialWorld } from "@/scene/world";
import type { World } from "@/scene/types";
import { t } from "@/i18n";

const REDUCED_QUERY = "(prefers-reduced-motion: reduce)";
function subscribeReducedMotion(cb: () => void) {
  const mq = window.matchMedia(REDUCED_QUERY);
  mq.addEventListener("change", cb);
  return () => mq.removeEventListener("change", cb);
}

const SceneCanvas = dynamic(() => import("@/components/SceneCanvas"), {
  ssr: false,
  loading: () => <p className="p-6 text-sm text-zinc-500">{t.sceneLoading}</p>,
});

type Bill = { duration_ms: number; tokens: number; cost_usd: number;
  agents: { agent_id: string; role: string; tokens: number; duration_ms: number; cost_usd: number }[] };
type Payload = { raw_answer: string; flagged: boolean; sources: Source[]; bill: Bill; disclaimer?: string; unverified_quotes?: number };

// useParams() reads runtime URL data, so it must sit under a Suspense boundary (Next.js requirement).
export default function RunPage() {
  return (
    <Suspense fallback={<p className="p-6 text-sm text-zinc-500">{t.waitingForEvents}</p>}>
      <AuthGate><RunView /></AuthGate>
    </Suspense>
  );
}

function RunView() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [lost, setLost] = useState(false);
  const [approving, setApproving] = useState(false);
  const [error, setError] = useState("");
  const [question, setQuestion] = useState("");
  const [line, setLine] = useState<{ status: string; ahead: number } | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [world, setWorld] = useState<World>(initialWorld());
  const [scene, setScene] = useState<SceneStatus>({ applied: 0, backlog: 0, speed: 1, playing: false });
  const prefersReduced = useSyncExternalStore(subscribeReducedMotion, () => window.matchMedia(REDUCED_QUERY).matches, () => false);
  const [override, setOverride] = useState<boolean | null>(null);   // the checkbox wins over the OS setting once touched
  const reduced = override ?? prefersReduced;
  const controls = useRef<SceneControls | null>(null);

  useEffect(() => { getRun(id).then((r) => setQuestion(r.question)).catch(() => {}); }, [id]);

  // Until the first event arrives the order may be waiting in line: ask how many are ahead of it.
  const started = events.length > 0;
  useEffect(() => {
    if (started) return;
    let live = true;
    const poll = () => getRun(id).then((r) => { if (live) setLine({ status: r.status, ahead: r.ahead ?? 0 }); }).catch(() => {});
    poll();
    const timer = setInterval(poll, 4000);
    return () => { live = false; clearInterval(timer); };
  }, [id, started]);

  // Replay + live. On reconnect the server replays everything; we de-duplicate by seq.
  useEffect(() => {
    const es = new EventSource(eventsUrl(id), { withCredentials: true });
    const onEvent = (m: MessageEvent) => {
      const ev: RunEvent = JSON.parse(m.data);
      setLost(false);
      setEvents((cur) => (cur.some((x) => x.seq === ev.seq) ? cur : [...cur, ev].sort((a, b) => a.seq - b.seq)));
      if (TERMINAL.has(ev.type)) es.close();
    };
    EVENT_TYPES.forEach((type) => es.addEventListener(type, onEvent as EventListener));
    es.onerror = () => {
      setLost(true);
      // an expired session also ends in an error event; check, and go to the login page if that is why
      getMe().catch((e) => { if (e instanceof ApiError && e.status === 401) router.replace(`/login?next=${encodeURIComponent(`/runs/${id}`)}`); });
    };
    return () => es.close();
  }, [id, router]);

  const pendingApproval = useMemo(() => {
    const req = events.findLast((e) => e.type === "approval.requested");
    return !!req && !events.some((e) => e.type === "approval.given") && !events.some((e) => TERMINAL.has(e.type));
  }, [events]);
  const served = events.find((e) => e.type === "order.served");
  const failed = events.find((e) => e.type === "run.failed");

  const approve = useCallback(async () => {
    setApproving(true); setError("");
    try { await approveRun(id); } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setApproving(false); }
  }, [id]);

  const status = failed ? "failed" : served ? "served" : pendingApproval ? "awaiting approval" : events.length ? "running" : "queued";

  return (
    <main className="mx-auto w-full max-w-7xl space-y-6 p-6">
      <header>
        <div className="flex justify-between"><Link href="/" className="text-sm text-zinc-500 underline">{t.newOrderLink}</Link><LogoutButton /></div>
        <h1 className="mt-2 text-xl font-semibold">{t.order}</h1>
        {question && <p className="text-sm text-zinc-600 dark:text-zinc-400">{question}</p>}
        <p className="mt-1 text-sm"><span className="text-zinc-500">{t.status}: </span><strong data-testid="status">{status}</strong></p>
      </header>

      {!started && line && waitingText(line.status, line.ahead, { waiting: t.waitingInLine, one: t.orderAhead, many: t.ordersAhead, starting: t.startingNow }) && (
        <p role="status" data-testid="queue-banner" className="rounded border border-sky-400 p-3 text-sm">
          {waitingText(line.status, line.ahead, { waiting: t.waitingInLine, one: t.orderAhead, many: t.ordersAhead, starting: t.startingNow })}
        </p>
      )}

      {pendingApproval && (
        <div className="rounded border border-amber-400 bg-amber-50 p-4 dark:bg-amber-950/30">
          <p className="mb-3 text-sm">{t.approvalNeeded}</p>
          <button onClick={approve} disabled={approving}
            className="rounded bg-amber-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-50">
            {approving ? t.approving : t.approve}
          </button>
          {error && <p role="alert" className="mt-2 text-sm text-red-600">{error}</p>}
        </div>
      )}

      {failed && (
        <div role="alert" className="rounded border border-red-400 bg-red-50 p-4 text-sm dark:bg-red-950/30">
          <strong>{t.failed}:</strong> {failed.payload.message}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3 text-sm" data-testid="controls">
        <span data-testid="playback-status" className={scene.backlog > 0 ? "font-medium text-amber-600" : "text-zinc-500"}>
          {scene.backlog > 0 ? `${t.catchingUp} ×${scene.speed} · ${scene.backlog} ${t.queued}` : t.live}
        </span>
        <button onClick={() => controls.current?.skip()} disabled={scene.backlog === 0}
          className="rounded border border-zinc-300 px-3 py-1 disabled:opacity-40 dark:border-zinc-700">{t.skipToNow}</button>
        <button onClick={() => controls.current?.replay()} disabled={events.length === 0}
          className="rounded border border-zinc-300 px-3 py-1 disabled:opacity-40 dark:border-zinc-700">{t.replay}</button>
        <label className="ml-auto flex items-center gap-1.5">
          <input type="checkbox" checked={reduced} onChange={(e) => setOverride(e.target.checked)} />{t.reducedMotion}
        </label>
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(300px,1fr)]">
        <SceneCanvas events={events} reducedMotion={reduced} selectedId={selected} onSelect={setSelected}
          onWorld={setWorld} onStatus={setScene} controlsRef={controls} />
        <aside className="space-y-6">
          <AgentPanel agentId={selected} world={world} events={events} />
          <Timeline events={events} lost={lost} />
        </aside>
      </div>

      {served && <Result runId={id} payload={served.payload as unknown as Payload} />}
    </main>
  );
}

function Result({ runId, payload }: { runId: string; payload: Payload }) {
  const { raw_answer, flagged, sources, bill, disclaimer, unverified_quotes } = payload;
  return (
    <>
      <Answer runId={runId} raw={raw_answer} sources={sources} flagged={flagged} unverified={unverified_quotes ?? 0} disclaimer={disclaimer} />
      <section>
        <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-zinc-500">{t.bill}</h2>
        <table className="w-full text-sm" data-testid="bill">
          <thead><tr className="border-b border-zinc-200 text-left text-zinc-500 dark:border-zinc-800">
            <th className="py-1">{t.billAgent}</th><th>{t.billRole}</th><th className="text-right">{t.billTokens}</th><th className="text-right">{t.billTime}</th>
          </tr></thead>
          <tbody>
            {bill.agents.map((a) => (
              <tr key={a.agent_id} className="border-b border-zinc-100 dark:border-zinc-900">
                <td className={`py-1 font-medium ${agentColor(a.agent_id)}`}>{a.agent_id}</td><td>{a.role}</td>
                <td className="text-right">{a.tokens.toLocaleString()}</td><td className="text-right">{(a.duration_ms / 1000).toFixed(1)}s</td>
              </tr>
            ))}
          </tbody>
          <tfoot><tr className="font-semibold">
            <td className="py-1" colSpan={2}>{t.billTotal}</td>
            <td className="text-right">{bill.tokens.toLocaleString()}</td><td className="text-right">{(bill.duration_ms / 1000).toFixed(1)}s</td>
          </tr></tfoot>
        </table>
        <p className="mt-1 text-xs text-zinc-500">{t.billCost}: ${bill.cost_usd.toFixed(4)}</p>
      </section>
    </>
  );
}

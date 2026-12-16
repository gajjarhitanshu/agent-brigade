"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { API, EVENT_TYPES, TERMINAL, approveRun, getRun, type RunEvent } from "@/lib/api";
import { agentColor, clock, summarize } from "@/lib/timeline";
import { t } from "@/i18n";

type Bill = { duration_ms: number; tokens: number; cost_usd: number;
  agents: { agent_id: string; role: string; tokens: number; duration_ms: number; cost_usd: number }[] };
type Source = { chunk_id: string; document: string; page: number | null };

// useParams() reads runtime URL data, so it must sit under a Suspense boundary (Next.js requirement).
export default function RunPage() {
  return (
    <Suspense fallback={<p className="p-6 text-sm text-zinc-500">{t.waitingForEvents}</p>}>
      <RunView />
    </Suspense>
  );
}

function RunView() {
  const { id } = useParams<{ id: string }>();
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [lost, setLost] = useState(false);
  const [approving, setApproving] = useState(false);
  const [error, setError] = useState("");
  const [question, setQuestion] = useState("");

  useEffect(() => { getRun(id).then((r) => setQuestion(r.question)).catch(() => {}); }, [id]);

  // Replay + live. On reconnect the server replays everything; we de-duplicate by seq.
  useEffect(() => {
    const es = new EventSource(`${API}/runs/${id}/events`);
    const onEvent = (m: MessageEvent) => {
      const ev: RunEvent = JSON.parse(m.data);
      setLost(false);
      setEvents((cur) => (cur.some((x) => x.seq === ev.seq) ? cur : [...cur, ev].sort((a, b) => a.seq - b.seq)));
      if (TERMINAL.has(ev.type)) es.close();
    };
    EVENT_TYPES.forEach((type) => es.addEventListener(type, onEvent as EventListener));
    es.onerror = () => setLost(true);
    return () => es.close();
  }, [id]);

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

  const start = events[0]?.ts;
  const status = failed ? "failed" : served ? "served" : pendingApproval ? "awaiting approval" : events.length ? "running" : "queued";

  return (
    <main className="mx-auto w-full max-w-4xl space-y-6 p-6">
      <header>
        <Link href="/" className="text-sm text-zinc-500 underline">{t.newOrderLink}</Link>
        <h1 className="mt-2 text-xl font-semibold">{t.order}</h1>
        {question && <p className="text-sm text-zinc-600 dark:text-zinc-400">{question}</p>}
        <p className="mt-1 text-sm"><span className="text-zinc-500">{t.status}: </span><strong data-testid="status">{status}</strong></p>
      </header>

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

      <section>
        <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-zinc-500">{t.timeline}</h2>
        {lost && <p className="mb-2 text-sm text-amber-600">{t.connectionLost}</p>}
        <ol className="space-y-0.5 font-mono text-xs leading-5" data-testid="timeline">
          {events.length === 0 && <li className="text-zinc-500">{t.waitingForEvents}</li>}
          {events.map((e) => (
            <li key={e.seq} className="flex gap-2">
              <span className="w-8 shrink-0 text-right text-zinc-400">{e.seq}</span>
              <span className="w-12 shrink-0 text-zinc-400">{clock(e.ts, start ?? e.ts)}</span>
              <span className={`w-24 shrink-0 font-semibold ${agentColor(e.agent_id)}`}>{e.agent_id ?? "—"}{e.task_id ? `/${e.task_id}` : ""}</span>
              <span className="w-36 shrink-0 text-zinc-500">{e.type}</span>
              <span className={e.type === "review.rejected" || e.type === "run.failed" ? "text-red-600" : ""}>{summarize(e)}</span>
            </li>
          ))}
        </ol>
      </section>

      {served && <Result payload={served.payload as { answer: string; flagged: boolean; sources: Source[]; bill: Bill }} />}
    </main>
  );
}

function Result({ payload }: { payload: { answer: string; flagged: boolean; sources: Source[]; bill: Bill } }) {
  const { answer, flagged, sources, bill } = payload;
  return (
    <>
      <section>
        <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-zinc-500">{t.answer}</h2>
        {flagged && <p role="alert" className="mb-2 rounded border border-amber-400 p-2 text-sm">{t.flagged}</p>}
        <pre data-testid="answer" className="whitespace-pre-wrap rounded border border-zinc-200 p-4 font-sans text-sm dark:border-zinc-800">{answer}</pre>
        <h3 className="mb-1 mt-4 text-sm font-semibold">{t.sources}</h3>
        {sources.length === 0 ? <p className="text-sm text-zinc-500">{t.noSources}</p> : (
          <ul className="list-disc pl-5 text-sm">
            {sources.map((s) => (
              <li key={s.chunk_id}>{s.document}{s.page ? `, ${t.page} ${s.page}` : ""} <code className="text-xs text-zinc-500">{s.chunk_id}</code></li>
            ))}
          </ul>
        )}
      </section>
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

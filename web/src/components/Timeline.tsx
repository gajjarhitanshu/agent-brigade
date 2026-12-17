import type { RunEvent } from "@/lib/api";
import { agentColor, clock, summarize } from "@/lib/timeline";
import { t } from "@/i18n";

/** The Phase 1 text timeline, one line per event. Stays beside the scene as the plain-text record. */
export function Timeline({ events, lost }: { events: RunEvent[]; lost: boolean }) {
  const start = events[0]?.ts;
  return (
    <section>
      <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-zinc-500">{t.timeline}</h2>
      {lost && <p className="mb-2 text-sm text-amber-600">{t.connectionLost}</p>}
      <ol className="max-h-[28rem] space-y-0.5 overflow-y-auto font-mono text-xs leading-5" data-testid="timeline">
        {events.length === 0 && <li className="text-zinc-500">{t.waitingForEvents}</li>}
        {events.map((e) => (
          <li key={e.seq} className="flex gap-2">
            <span className="w-7 shrink-0 text-right text-zinc-400">{e.seq}</span>
            <span className="w-10 shrink-0 text-zinc-400">{clock(e.ts, start ?? e.ts)}</span>
            <span className={`w-20 shrink-0 font-semibold ${agentColor(e.agent_id)}`}>{e.agent_id ?? "—"}{e.task_id ? `/${e.task_id}` : ""}</span>
            <span className="w-32 shrink-0 text-zinc-500">{e.type}</span>
            <span className={e.type === "review.rejected" || e.type === "run.failed" ? "text-red-600" : ""}>{summarize(e)}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}

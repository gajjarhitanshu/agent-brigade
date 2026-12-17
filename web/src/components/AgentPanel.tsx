import type { RunEvent } from "@/lib/api";
import { agentColor, clock, summarize } from "@/lib/timeline";
import type { World } from "@/scene/types";
import { t } from "@/i18n";

/** Click a character in the restaurant: its role, what it is doing now, and its own slice of the event log. */
export function AgentPanel({ agentId, world, events }: { agentId: string | null; world: World; events: RunEvent[] }) {
  if (!agentId) {
    return <section data-testid="agent-panel"><h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-zinc-500">{t.agentPanel}</h2>
      <p className="text-sm text-zinc-500">{t.clickToInspect}</p></section>;
  }
  const waiter = world.waiters[agentId];
  const hired = events.find((e) => e.type === "waiter.hired" && e.agent_id === agentId);
  const task = waiter?.taskId ? world.tasks[waiter.taskId] : undefined;
  const mine = events.filter((e) => e.agent_id === agentId);
  const start = events[0]?.ts;
  const status = waiter ? waiter.status : world.manager.status;
  return (
    <section data-testid="agent-panel" data-agent={agentId}>
      <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-zinc-500">{t.agentPanel}</h2>
      <p className={`text-base font-semibold ${agentColor(agentId)}`}>{agentId === "manager" ? t.manager : agentId}</p>
      <dl className="mb-2 mt-1 grid grid-cols-[5.5rem_1fr] gap-y-0.5 text-sm">
        {waiter && <><dt className="text-zinc-500">{t.role}</dt><dd>{waiter.role}</dd></>}
        {hired && <><dt className="text-zinc-500">{t.tools}</dt><dd>{(hired.payload.tools ?? []).join(", ") || "—"}</dd></>}
        <dt className="text-zinc-500">{t.status}</dt><dd>{status}</dd>
        <dt className="text-zinc-500">{t.doing}</dt>
        <dd>{task ? `${task.id}: ${task.instruction}` : (agentId === "manager" ? world.manager.bubble : waiter?.bubble) ?? t.nothing}</dd>
      </dl>
      <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-zinc-500">{t.log}</h3>
      <ol className="max-h-56 space-y-0.5 overflow-y-auto font-mono text-xs leading-5" data-testid="agent-log">
        {mine.length === 0 && <li className="text-zinc-500">{t.noLog}</li>}
        {mine.map((e) => (
          <li key={e.seq} className="flex gap-2"><span className="w-10 shrink-0 text-zinc-400">{clock(e.ts, start ?? e.ts)}</span>
            <span className="w-28 shrink-0 text-zinc-500">{e.type}</span><span>{summarize(e)}</span></li>
        ))}
      </ol>
    </section>
  );
}

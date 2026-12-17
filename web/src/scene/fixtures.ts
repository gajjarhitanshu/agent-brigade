import type { RunEvent } from "@/lib/api";
import cleanThree from "./__fixtures__/clean_three_waiters.json";
import parallel from "./__fixtures__/parallel_two_rejections.json";
import rejectRetry from "./__fixtures__/reject_retry.json";

/** Real event logs captured from real runs (see PROGRESS.md). */
export const FIXTURES: Record<string, RunEvent[]> = {
  clean_three_waiters: cleanThree as RunEvent[],
  parallel_two_rejections: parallel as RunEvent[],
  reject_retry: rejectRetry as RunEvent[],
};

export const FAILED_RUN = (): RunEvent[] => {
  const ev = (seq: number, type: string, agent_id: string | null, payload: object, task_id: string | null = null): RunEvent =>
    ({ run_id: "f", seq, type, agent_id, task_id, payload, ts: `2026-12-17T10:00:0${seq}Z` });
  return [
    ev(1, "order.received", "manager", { question: "q?", documents: ["a.pdf"], pack_id: "demo_research" }),
    ev(2, "plan.created", "manager", { summary: "s", tasks: [{ id: "t1", role: "reader", instruction: "read", depends_on: [] }] }),
    ev(3, "waiter.hired", "waiter-1", { role: "reader", tools: ["pdf_parse"] }),
    ev(4, "run.failed", "manager", { message: "Gemini quota exhausted and local model unreachable" }),
  ];
};

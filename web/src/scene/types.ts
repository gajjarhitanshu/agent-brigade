export type Pt = { x: number; y: number };

/** The eight character states from DEVELOP.md. A Rive file would expose the same names. */
export type CharacterState =
  | "idle" | "walking" | "carrying" | "thinking"
  | "usingStation" | "waiting" | "celebrating" | "alarmed";

export type TaskStatus = "todo" | "waiting" | "running" | "done";
export type WaiterStatus = "idle" | "waiting" | "working" | "alarmed" | "celebrating";

export interface TaskView {
  id: string; role: string; instruction: string; deps: string[]; status: TaskStatus; attempt: number;
}
export interface WaiterView {
  id: string; role: string; slot: number; status: WaiterStatus; bubble: string | null; taskId: string | null;
}
export interface ManagerView {
  at: "desk" | "pass" | "table";
  status: "idle" | "thinking" | "carrying" | "celebrating" | "alarmed";
  bubble: string | null;
}
export type TableState = "empty" | "ordered" | "awaiting_approval" | "approved" | "served" | "failed";

/** Everything the scene shows, as a pure function of the events applied so far. */
export interface World {
  seq: number;
  question: string;
  documents: string[];
  planned: boolean;
  summary: string;
  tasks: Record<string, TaskView>;
  taskOrder: string[];
  waiters: Record<string, WaiterView>;
  waiterOrder: string[];
  manager: ManagerView;
  pass: { plates: string[]; verdict: "passed" | "rejected" | null; reason: string | null };
  pantry: { books: string[] };
  table: { state: TableState; flagged: boolean };
  bill: { tokens: number; duration_ms: number } | null;
  error: string | null;
}

export type Zone = "pass" | "board" | "table" | "kitchen" | "pantry";

/** One animation step. Beats play in order; `group` plays its children in parallel. */
export type Beat =
  | { k: "spawn"; actor: string; at: Pt }
  | { k: "move"; actor: string; to: Pt; ms: number }
  | { k: "state"; actor: string; s: CharacterState; ms: number }
  | { k: "say"; actor: string; text: string; ms: number }
  | { k: "item"; actor: string; item: string | null }
  | { k: "flash"; zone: Zone; color: number; ms: number }
  | { k: "fly"; from: Pt; to: Pt; label: string; ms: number }
  | { k: "wait"; ms: number }
  | { k: "group"; beats: Beat[] };

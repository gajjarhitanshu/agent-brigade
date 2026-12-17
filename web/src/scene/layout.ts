import type { Pt, Zone } from "./types";

export const W = 1200;
export const H = 700;

export const ZONES: Record<string, { x: number; y: number; w: number; h: number; label: string; color: number }> = {
  manager: { x: 10, y: 10, w: 400, h: 300, label: "Manager's desk", color: 0xf6e7c8 },
  kitchen: { x: 420, y: 10, w: 420, h: 300, label: "Kitchen", color: 0xdfe9ee },
  pantry: { x: 850, y: 10, w: 340, h: 300, label: "Pantry", color: 0xe6efdc },
  pass: { x: 420, y: 318, w: 420, h: 58, label: "The pass", color: 0xd8d3cb },
  dining: { x: 10, y: 390, w: 1180, h: 300, label: "Dining room", color: 0xf1dfd1 },
};

export const DESK: Pt = { x: 215, y: 205 };
export const BOARD = { x: 30, y: 34, w: 360, h: 128 };
export const DOOR: Pt = { x: -40, y: 292 };
export const TABLE: Pt = { x: 600, y: 540 };
export const MANAGER_AT: Record<"desk" | "pass" | "table", Pt> = {
  desk: DESK, pass: { x: 630, y: 410 }, table: { x: 540, y: 560 },
};

export const MAX_SLOTS = 7;
export const slotPos = (i: number): Pt => ({ x: 52 + i * 52, y: 292 });

export const STATIONS: Record<string, Pt & { label: string }> = {
  pdf_parse: { x: 505, y: 215, label: "PDF station" },
  calculator: { x: 640, y: 215, label: "Calculator" },
  kb_search: { x: 885, y: 240, label: "Search desk" },
  date_calc: { x: 770, y: 215, label: "Calendar" },
  generic: { x: 700, y: 268, label: "Station" },
};
export const stationFor = (tool: string) => STATIONS[tool] ?? STATIONS.generic;

export const SHELF: Pt = { x: 1010, y: 150 };
export const SHELF_RECT = { x: 880, y: 70, w: 280, h: 90 };
export const plateSpot = (k: number): Pt => ({ x: 452 + k * 46, y: 348 });
export const plateStand = (k: number): Pt => ({ x: 452 + k * 46, y: 298 });

export const zoneRect = (z: Zone) =>
  ({ pass: ZONES.pass, kitchen: ZONES.kitchen, pantry: ZONES.pantry, table: { x: 480, y: 480, w: 240, h: 130 },
     board: { x: BOARD.x, y: BOARD.y, w: BOARD.w, h: BOARD.h } })[z];

/** Stable colour per role so a name tag always means the same job. */
const ROLE_COLORS = [0x2f80ed, 0x27ae60, 0xbb6bd9, 0xf2994a, 0x00a6a6, 0xeb5757, 0x8aa100, 0x6c5ce7];
export function roleColor(role: string): number {
  let h = 0;
  for (const c of role) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return ROLE_COLORS[h % ROLE_COLORS.length];
}
export const MANAGER_COLOR = 0xd4881f;

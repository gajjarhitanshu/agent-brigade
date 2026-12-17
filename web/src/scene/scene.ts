import { Application, Container, Graphics, Rectangle, Text, TextStyle, type Ticker } from "pixi.js";
import type { RunEvent } from "@/lib/api";
import { beatsFor } from "./choreography";
import type { Character, CharacterFactory } from "./character";
import { domePoints, vectorCharacter } from "./character";
import {
  BOARD, DESK, H, MANAGER_AT, MANAGER_COLOR, SHELF_RECT, STATIONS, TABLE, W, ZONES,
  plateSpot, roleColor, slotPos, zoneRect,
} from "./layout";
import type { Beat, CharacterState, Pt, World, WaiterStatus } from "./types";
import { initialWorld } from "./world";

const txt = (text: string, size = 11, fill = 0x333333, bold = false, wrap = 0) =>
  new Text({ text, style: new TextStyle({ fontFamily: "system-ui, -apple-system, Segoe UI, sans-serif", fontSize: size, fill,
    fontWeight: bold ? "700" : "500", wordWrap: wrap > 0, wordWrapWidth: wrap, align: "left" }) });
const cut = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1) + "…" : s);
const ease = (p: number) => (p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2);
const hashColor = (s: string) => { let h = 7; for (const c of s) h = (h * 33 + c.charCodeAt(0)) >>> 0; return [0xb5523b, 0x3b6ea5, 0x4f8a5b, 0x8a5aa5, 0xb58a2f, 0x3b8a8a][h % 6]; };
const STATUS_COLOR = { todo: 0x9aa0a6, waiting: 0xf2c94c, running: 0x2f80ed, done: 0x27ae60 } as const;

const WAITER_STATE: Record<WaiterStatus, CharacterState> = {
  idle: "idle", waiting: "waiting", working: "thinking", alarmed: "alarmed", celebrating: "celebrating",
};

export interface SceneOptions { factory?: CharacterFactory; onSelect?: (agentId: string | null) => void }
type Token = { cancelled: boolean };

export class SceneController {
  private bg = new Container();
  private dyn = new Container();
  private actors = new Container();
  private fx = new Container();
  private chars = new Map<string, Character>();
  private factory: CharacterFactory;
  private onSelect: (id: string | null) => void;
  private token: Token = { cancelled: false };
  private motion = true;
  private selected: string | null = null;
  private lastWorld: World = initialWorld();
  private tickFn = (t: Ticker) => { for (const c of this.chars.values()) c.tick(t.deltaMS); };

  constructor(private app: Application, opts: SceneOptions = {}) {
    this.factory = opts.factory ?? vectorCharacter;
    this.onSelect = opts.onSelect ?? (() => {});
    this.actors.sortableChildren = true;
    app.stage.addChild(this.bg, this.dyn, this.actors, this.fx);
    app.stage.eventMode = "static";
    app.stage.hitArea = new Rectangle(0, 0, W, H);
    app.stage.on("pointertap", (e) => { if (e.target === app.stage) this.select(null); });
    this.drawStatic();
    this.ensure("manager", { kind: "manager", label: "Manager", color: MANAGER_COLOR });
    this.settle(initialWorld());
    app.ticker.add(this.tickFn);
  }

  // ---------- public API ----------
  setMotion(on: boolean) { this.motion = on; for (const c of this.chars.values()) c.setMotion(on); }
  /** Highlight only (used when the page changes the selection). */
  highlight(id: string | null) {
    this.selected = id;
    for (const [cid, c] of this.chars) c.setSelected(cid === id);
  }
  /** User clicked a character (or empty floor): highlight and tell the page. */
  select(id: string | null) {
    this.highlight(id);
    this.onSelect(id);
  }
  /** Stop the animation in flight. The next settle()/snap puts everything where it belongs. */
  cancel() { this.token.cancelled = true; this.fx.removeChildren().forEach((c) => c.destroy({ children: true })); }
  reset() {
    this.cancel();
    for (const [id, c] of [...this.chars]) if (id !== "manager") { c.destroy(); this.chars.delete(id); }
    this.settle(initialWorld());
  }
  destroy() { this.cancel(); this.app.ticker.remove(this.tickFn); }
  /** Where the scene stands right now, for tests and the debug attribute. */
  snapshot() {
    return Object.fromEntries([...this.chars].map(([id, c]) => [id, { state: c.state, x: Math.round(c.view.x), y: Math.round(c.view.y) }]));
  }

  /** Animate `ev`, then snap to the exact world for `after` so the animation can never leave drift behind. */
  async play(ev: RunEvent, before: World, after: World, speed: number): Promise<void> {
    this.token = { cancelled: false };
    const token = this.token;
    if (this.motion) {
      this.prepare(after);
      for (const b of beatsFor(ev, before, after)) {
        if (token.cancelled) return;
        await this.run(b, speed, token);
      }
    }
    if (!token.cancelled) this.settle(after);
  }

  // ---------- canonical state ----------
  settle(world: World) {
    this.lastWorld = world;
    this.prepare(world);
    this.carrying.clear();
    for (const id of [...this.chars.keys()]) {
      if (id !== "manager" && !world.waiters[id]) { this.chars.get(id)!.destroy(); this.chars.delete(id); }
    }
    for (const wv of Object.values(world.waiters)) {
      const c = this.chars.get(wv.id)!;
      const p = slotPos(wv.slot);
      c.view.position.set(p.x, p.y); c.view.zIndex = p.y;
      c.setFacing(1); c.setMoving(false); c.setCarry(null);
      c.setState(WAITER_STATE[wv.status]); c.setBubble(wv.bubble);
    }
    const m = this.chars.get("manager")!;
    const mp = MANAGER_AT[world.manager.at];
    m.view.position.set(mp.x, mp.y); m.view.zIndex = mp.y;
    m.setFacing(1); m.setMoving(false);
    m.setCarry(world.manager.status === "carrying" ? "dish" : null);
    m.setState(world.manager.status === "carrying" ? "carrying" : world.manager.status);
    m.setBubble(world.manager.bubble);
    this.drawDynamic(world);
    for (const [id, c] of this.chars) c.setSelected(id === this.selected);
  }

  /** Make sure every character the world mentions exists (created at its slot, so a snap never shows empty tables). */
  private prepare(world: World) {
    for (const wv of Object.values(world.waiters)) {
      if (!this.chars.has(wv.id)) {
        const c = this.ensure(wv.id, { kind: "waiter", label: `${wv.id.replace("waiter-", "W")} · ${wv.role}`, color: roleColor(wv.role), tagRow: wv.slot % 2 });
        const p = slotPos(wv.slot); c.view.position.set(p.x, p.y);
      }
    }
  }

  private ensure(id: string, spec: { kind: "manager" | "waiter"; label: string; color: number; tagRow?: number }): Character {
    let c = this.chars.get(id);
    if (!c) {
      c = this.factory({ id, ...spec });
      c.setMotion(this.motion);
      c.view.on("pointertap", (e) => { e.stopPropagation(); this.select(id); });
      this.actors.addChild(c.view);
      this.chars.set(id, c);
    }
    return c;
  }

  // ---------- beats ----------
  private tween(ms: number, speed: number, token: Token, fn: (p: number) => void): Promise<void> {
    if (ms <= 0) { fn(1); return Promise.resolve(); }
    return new Promise((resolve) => {
      let el = 0;
      const tick = (t: Ticker) => {
        if (token.cancelled) { this.app.ticker.remove(tick); resolve(); return; }
        el += t.deltaMS * speed;
        const p = Math.min(1, el / ms);
        fn(p);
        if (p >= 1) { this.app.ticker.remove(tick); resolve(); }
      };
      this.app.ticker.add(tick);
    });
  }

  private async run(b: Beat, speed: number, token: Token): Promise<void> {
    const actor = "actor" in b ? this.chars.get(b.actor) : undefined;
    switch (b.k) {
      case "spawn": {
        const c = this.ensure(b.actor, this.specFor(b.actor));
        c.view.position.set(b.at.x, b.at.y); c.setState("walking");
        return;
      }
      case "group": await Promise.all(b.beats.map((x) => this.run(x, speed, token))); return;
      case "wait": return this.tween(b.ms, speed, token, () => {});
      case "item":
        actor?.setCarry(b.item);
        if (b.item) this.carrying.add(b.actor); else this.carrying.delete(b.actor);
        return;
      case "state": if (actor) { actor.setState(b.s); } return this.tween(b.ms, speed, token, () => {});
      case "say": if (actor) actor.setBubble(b.text); return this.tween(b.ms, speed, token, () => {});
      case "move": {
        if (!actor) return;
        const from: Pt = { x: actor.view.x, y: actor.view.y };
        actor.setFacing(b.to.x - from.x); actor.setMoving(true);
        actor.setState(this.carrying.has(b.actor) ? "carrying" : "walking");
        await this.tween(b.ms, speed, token, (p) => {
          const e = ease(p);
          actor.view.position.set(from.x + (b.to.x - from.x) * e, from.y + (b.to.y - from.y) * e);
          actor.view.zIndex = actor.view.y;
        });
        actor.setMoving(false); actor.setState(this.carrying.has(b.actor) ? "carrying" : "idle");
        return;
      }
      case "flash": {
        const r = zoneRect(b.zone);
        const g = new Graphics().roundRect(r.x, r.y, r.w, r.h, 12).fill({ color: b.color, alpha: 1 });
        this.fx.addChild(g);
        await this.tween(b.ms, speed, token, (p) => { g.alpha = 0.45 * Math.sin(p * Math.PI); });
        g.destroy(); return;
      }
      case "fly": {
        const c = new Container();
        c.addChild(new Graphics().roundRect(-14, -9, 28, 18, 3).fill(0xfffbe6).stroke({ width: 1.5, color: 0xb58a2f }));
        const l = txt(cut(b.label, 6), 9, 0x6b4e00, true); l.anchor.set(0.5); c.addChild(l);
        this.fx.addChild(c);
        await this.tween(b.ms, speed, token, (p) => {
          const e = ease(p);
          c.position.set(b.from.x + (b.to.x - b.from.x) * e, b.from.y + (b.to.y - b.from.y) * e - Math.sin(p * Math.PI) * 36);
        });
        c.destroy({ children: true }); return;
      }
    }
  }

  private carrying = new Set<string>();
  private specFor(id: string) {
    const wv = this.lastWorld.waiters[id];
    return { kind: "waiter" as const, label: `${id.replace("waiter-", "W")} · ${wv?.role ?? "waiter"}`, color: roleColor(wv?.role ?? id), tagRow: (wv?.slot ?? 0) % 2 };
  }

  // ---------- drawing ----------
  private drawStatic() {
    const g = new Graphics().rect(0, 0, W, H).fill(0xefe9df);
    this.bg.addChild(g);
    for (const z of Object.values(ZONES)) {
      this.bg.addChild(new Graphics().roundRect(z.x, z.y, z.w, z.h, 14).fill(z.color).stroke({ width: 2, color: 0xffffff, alpha: 0.7 }));
      const l = txt(z.label.toUpperCase(), 10, 0x6b6558, true); l.alpha = 0.8; l.position.set(z.x + 12, z.y + 8); this.bg.addChild(l);
    }
    // dining room floor
    const d = ZONES.dining;
    for (let i = 0; i < 30; i++) for (let j = 0; j < 6; j++) if ((i + j) % 2 === 0) this.bg.addChild(new Graphics().rect(d.x + 20 + i * 38, d.y + 30 + j * 38, 38, 38).fill({ color: 0xffffff, alpha: 0.18 }));
    // manager's desk + menu board frame
    this.bg.addChild(new Graphics().roundRect(BOARD.x, BOARD.y, BOARD.w, BOARD.h, 8).fill(0x2f4a3a).stroke({ width: 5, color: 0x7a5a3a }));
    this.bg.addChild(new Graphics().roundRect(DESK.x - 70, DESK.y + 8, 140, 34, 6).fill(0x8a5a3c).roundRect(DESK.x - 22, DESK.y - 8, 44, 18, 3).fill(0x555a66));
    // kitchen stations
    for (const [k, s] of Object.entries(STATIONS)) {
      if (k === "kb_search" || k === "generic") continue;
      this.bg.addChild(new Graphics().roundRect(s.x - 44, s.y - 6, 88, 38, 6).fill(0x9aa6ad).rect(s.x - 44, s.y - 6, 88, 8).fill(0x7c8890));
      const l = txt(s.label, 10, 0x2b3338, true); l.anchor.set(0.5); l.position.set(s.x, s.y + 16); this.bg.addChild(l);
    }
    const sd = STATIONS.kb_search;
    this.bg.addChild(new Graphics().roundRect(sd.x - 44, sd.y - 6, 88, 38, 6).fill(0x8fa07a));
    const sl = txt(sd.label, 10, 0x2b3338, true); sl.anchor.set(0.5); sl.position.set(sd.x, sd.y + 16); this.bg.addChild(sl);
    // pantry shelf
    this.bg.addChild(new Graphics().roundRect(SHELF_RECT.x, SHELF_RECT.y, SHELF_RECT.w, SHELF_RECT.h, 6).fill(0x8a6a4a).rect(SHELF_RECT.x + 6, SHELF_RECT.y + 8, SHELF_RECT.w - 12, SHELF_RECT.h - 16).fill(0x5f4630));
    // pass counter
    const p = ZONES.pass;
    this.bg.addChild(new Graphics().roundRect(p.x + 10, p.y + 26, p.w - 20, 24, 5).fill(0x9b9588));
    // table
    this.bg.addChild(new Graphics().ellipse(TABLE.x, TABLE.y + 12, 70, 34).fill(0xfdfbf6).stroke({ width: 3, color: 0xb9ab95 }).roundRect(TABLE.x - 6, TABLE.y + 40, 12, 26, 3).fill(0xb9ab95));
    const door = txt("DOOR ▶", 9, 0x6b6558, true); door.position.set(4, 262); this.bg.addChild(door);
  }

  private drawDynamic(w: World) {
    this.dyn.removeChildren().forEach((c) => c.destroy({ children: true }));
    const D = this.dyn;
    // menu board
    const title = txt("MENU BOARD", 10, 0xf4f1e6, true); title.position.set(BOARD.x + 10, BOARD.y + 6); D.addChild(title);
    const sum = txt(w.planned ? cut(w.summary, 52) : "waiting for the plan…", 10, 0xd9e6d0, false); sum.position.set(BOARD.x + 10, BOARD.y + 20); D.addChild(sum);
    w.taskOrder.slice(0, 7).forEach((id, i) => {
      const t = w.tasks[id], y = BOARD.y + 40 + i * 12.5;
      D.addChild(new Graphics().circle(BOARD.x + 16, y + 6, 4).fill(STATUS_COLOR[t.status]));
      const l = txt(`${t.id} ${t.role}${t.deps.length ? " ← " + t.deps.join(",") : ""}${t.attempt ? `  (try ${t.attempt + 1})` : ""}`, 10, 0xf4f1e6);
      l.position.set(BOARD.x + 26, y); D.addChild(l);
    });
    // pass: plates + lamp
    w.pass.plates.slice(0, 9).forEach((id, k) => {
      const s = plateSpot(k);
      D.addChild(new Graphics().ellipse(s.x, s.y, 17, 5).fill(0xffffff).stroke({ width: 1.5, color: 0x999999 }).circle(s.x, s.y - 6, 6).fill(0xd4881f));
      const l = txt(id, 9, 0x3a362f, true); l.anchor.set(0.5, 0); l.position.set(s.x, s.y + 8); D.addChild(l);
    });
    const lamp = w.pass.verdict === "passed" ? 0x27ae60 : w.pass.verdict === "rejected" ? 0xeb5757 : 0xb0aca3;
    D.addChild(new Graphics().circle(ZONES.pass.x + ZONES.pass.w - 24, ZONES.pass.y + 14, 8).fill(lamp).stroke({ width: 2, color: 0x6b6558 }));
    // pantry books
    w.pantry.books.slice(0, 6).forEach((doc, i) => {
      const x = SHELF_RECT.x + 16 + i * 40, y = SHELF_RECT.y + 12;
      D.addChild(new Graphics().roundRect(x, y, 30, SHELF_RECT.h - 24, 2).fill(hashColor(doc)));
      const l = txt(cut(doc.replace(/\.[a-z]+$/i, ""), 14), 8, 0xffffff, true); l.anchor.set(0.5); l.rotation = -Math.PI / 2; l.position.set(x + 15, y + (SHELF_RECT.h - 24) / 2); D.addChild(l);
    });
    // dining table
    const q = txt(w.question ? `Order: ${cut(w.question, 80)}` : "No order yet", 11, 0x5a4a3a, true);
    q.position.set(ZONES.dining.x + 130, ZONES.dining.y + 8); D.addChild(q);
    const cx = TABLE.x, cy = TABLE.y;
    const ts = w.table.state;
    if (ts !== "empty") {
      D.addChild(new Graphics().circle(cx + 120, cy + 40, 12).fill(SKINTONE).roundRect(cx + 108, cy + 52, 24, 30, 6).fill(0x5b7aa6));
      if (ts === "awaiting_approval") D.addChild(new Graphics().roundRect(cx + 130, cy + 22, 6, 28, 3).fill(SKINTONE));
    }
    const note = (s: string, color: number) => { const l = txt(s, 12, color, true); l.anchor.set(0.5); l.position.set(cx, cy - 36); D.addChild(l); };
    if (ts === "ordered") D.addChild(new Graphics().roundRect(cx - 14, cy - 4, 28, 18, 3).fill(0xfffbe6).stroke({ width: 1.5, color: 0xb58a2f }));
    if (ts === "awaiting_approval") { note("Waiting for your approval", 0xb06f00); D.addChild(new Graphics().ellipse(cx, cy + 12, 76, 38).stroke({ width: 3, color: 0xf2c94c })); }
    if (ts === "approved") note("Approved ✓", 0x1e8449);
    if (ts === "served") {
      D.addChild(new Graphics().ellipse(cx, cy + 12, 22, 6).fill(0xc9c9c9).poly(domePoints(cx, cy + 12, 19)).fill(0xe8e8e8).circle(cx, cy - 8, 3).fill(0xaaaaaa));
      note(w.table.flagged ? "Served (flagged: not fully verified)" : "Served!", w.table.flagged ? 0xb06f00 : 0x1e8449);
      if (w.bill) {
        const r = txt(`BILL\n${w.bill.tokens.toLocaleString()} tokens\n${(w.bill.duration_ms / 1000).toFixed(0)} s`, 10, 0x3a362f, true);
        r.position.set(cx + 82, cy - 6); D.addChild(new Graphics().roundRect(cx + 76, cy - 12, 78, 52, 4).fill(0xffffff).stroke({ width: 1, color: 0xbbb }), r);
      }
    }
    if (ts === "failed") { note("Closed: " + cut(w.error ?? "failed", 40), 0xc0392b); D.addChild(new Graphics().ellipse(cx, cy + 12, 76, 38).stroke({ width: 3, color: 0xeb5757 })); }
  }
}
const SKINTONE = 0xf2c9a0;

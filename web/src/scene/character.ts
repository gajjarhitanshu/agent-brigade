import { Container, Graphics, Text, TextStyle } from "pixi.js";
import type { CharacterState } from "./types";

export interface CharacterSpec { id: string; kind: "manager" | "waiter"; label: string; color: number; tagRow?: number }

/**
 * What the scene needs from a character. The flat-vector implementation below draws with PixiJS;
 * a Rive-backed one would implement the same interface (state names map 1:1 to a Rive state machine input),
 * so swapping art never touches the choreography or playback.
 */
export interface Character {
  readonly id: string;
  readonly view: Container;
  readonly state: CharacterState;
  setState(s: CharacterState): void;
  setMoving(moving: boolean): void;
  setFacing(dx: number): void;
  setBubble(text: string | null): void;
  setCarry(item: string | null): void;
  setSelected(on: boolean): void;
  setMotion(on: boolean): void; // false = reduced motion: still poses, no swinging/bobbing/shaking
  tick(dtMs: number): void;
  destroy(): void;
}
export type CharacterFactory = (spec: CharacterSpec) => Character;

const SKIN = 0xf2c9a0, DARK = 0x2b2b33, WHITE = 0xfafafa;
const font = (size: number, fill: number, bold = false) =>
  new TextStyle({ fontFamily: "system-ui, -apple-system, Segoe UI, sans-serif", fontSize: size, fill, fontWeight: bold ? "700" : "500", align: "center" });

/** Semicircle dome as a closed polygon. (Pixi's arc() continues from the previous point, which draws stray edges.) */
export function domePoints(cx: number, cy: number, r: number, steps = 14): number[] {
  const pts: number[] = [];
  for (let i = 0; i <= steps; i++) { const a = Math.PI + (Math.PI * i) / steps; pts.push(cx + r * Math.cos(a), cy + r * Math.sin(a)); }
  return pts;
}

function limb(w: number, h: number, color: number, round = 3): Graphics {
  const g = new Graphics().roundRect(-w / 2, 0, w, h, round).fill(color);
  return g;
}

export const vectorCharacter: CharacterFactory = (spec) => {
  const root = new Container();
  const ring = new Graphics().ellipse(0, 2, 26, 8).stroke({ width: 3, color: 0x2f80ed }).fill({ color: 0x2f80ed, alpha: 0.12 });
  ring.visible = false;
  const shadow = new Graphics().ellipse(0, 2, 16, 5).fill({ color: 0x000000, alpha: 0.18 });
  const body = new Container();           // flips with facing; bobs and jumps
  const jacket = spec.kind === "manager" ? 0x3b2f2f : spec.color;

  const legL = limb(8, 22, DARK), legR = limb(8, 22, DARK);
  legL.position.set(-6, -22); legR.position.set(6, -22);
  const torso = new Graphics().roundRect(-14, -54, 28, 34, 6).fill(jacket);
  if (spec.kind === "waiter") torso.roundRect(-9, -40, 18, 20, 3).fill(WHITE);          // apron
  else torso.poly([-4, -54, 4, -54, 0, -40]).fill(WHITE).roundRect(-3, -46, 6, 5, 2).fill(0xd4881f); // shirt + bow tie
  const armL = limb(7, 24, jacket), armR = limb(7, 24, jacket);
  armL.position.set(-17, -50); armR.position.set(17, -50);
  const head = new Container();
  head.position.set(0, -66);
  head.addChild(new Graphics().circle(0, 0, 12).fill(SKIN));
  head.addChild(spec.kind === "waiter"
    ? new Graphics().roundRect(-13, -14, 26, 9, 4).fill(spec.color).rect(-3, -18, 6, 5).fill(spec.color)   // cap
    : new Graphics().roundRect(-12, -16, 24, 10, 5).fill(0x4a3a2a));                                        // hair
  const face = new Graphics();
  head.addChild(face);
  body.addChild(legL, legR, torso, armL, armR, head);

  const item = new Container();           // carried thing, held in front
  item.position.set(16, -44);
  item.visible = false;

  const tag = new Container();
  const tagText = new Text({ text: spec.label, style: font(10, 0xffffff, true) });
  tagText.anchor.set(0.5);
  const tagBg = new Graphics().roundRect(-tagText.width / 2 - 6, -8, tagText.width + 12, 16, 8).fill(spec.color);
  tag.addChild(tagBg, tagText);
  tag.position.set(0, 16 + (spec.tagRow ?? 0) * 17);

  const bubble = new Container();
  bubble.visible = false;
  bubble.position.set(0, -100);
  const bang = new Text({ text: "!", style: font(26, 0xeb5757, true) });
  bang.anchor.set(0.5); bang.position.set(0, -92); bang.visible = false;

  root.addChild(ring, shadow, body, item, tag, bubble, bang);
  root.scale.set(1.2);
  root.eventMode = "static";
  root.cursor = "pointer";
  root.hitArea = { contains: (x: number, y: number) => x > -26 && x < 26 && y > -84 && y < 24 } as never;

  let state: CharacterState = "idle", moving = false, motion = true, t = Math.random() * 6, facing = 1;

  const drawFace = (open: boolean, smile: boolean) => {
    face.clear().circle(-4, -1, 1.6).fill(DARK).circle(4, -1, 1.6).fill(DARK);
    if (open) face.ellipse(0, 6, 2.6, 3.4).fill(DARK);
    else if (smile) face.moveTo(-4, 5).quadraticCurveTo(0, 9, 4, 5).stroke({ width: 1.5, color: DARK });
    else face.moveTo(-3, 6).lineTo(3, 6).stroke({ width: 1.5, color: DARK });
  };
  drawFace(false, false);

  const setArms = (l: number, r: number) => { armL.rotation = -l; armR.rotation = r; }; // positive = raised outward

  function pose(dt: number) {
    t += dt / 1000;
    const k = motion ? 1 : 0;                         // reduced motion: freeze oscillations at a neutral phase
    const s = (f: number, ph = 0) => (motion ? Math.sin(t * f + ph) : 0);
    let y = 0, x = 0, lLeg = 0, rLeg = 0, open = false, smile = false;
    switch (state) {
      case "walking": case "carrying": case "idle": case "waiting": case "thinking": case "usingStation": case "celebrating": case "alarmed": break;
    }
    if (moving) { lLeg = 0.6 * s(12); rLeg = -lLeg; y = -Math.abs(s(12)) * 2.5; }
    switch (state) {
      case "idle": setArms(0.1 + 0.05 * s(2), 0.1 - 0.05 * s(2)); y += s(2) * 1; smile = true; break;
      case "walking": setArms(0.5 * s(12), -0.5 * s(12)); smile = true; break;
      case "carrying": setArms(1.5, 1.5); smile = true; break;
      case "thinking": setArms(0.1, 2.5); head.rotation = 0.12 * k; y += s(1.5) * 0.8; break;
      case "usingStation": setArms(1.0, 1.1 + 0.5 * s(14)); y += s(14) * 0.8; break;
      case "waiting": setArms(0.1, 2.0); rLeg = 0.35 * Math.max(0, s(6)); break;
      case "celebrating": setArms(2.7 + 0.2 * s(9), 2.7 - 0.2 * s(9)); y -= Math.abs(s(7)) * 14; open = true; smile = true; break;
      case "alarmed": setArms(2.4, 2.4); x = 2.2 * s(40); open = true; break;
    }
    if (state !== "thinking") head.rotation = 0;
    legL.rotation = lLeg; legR.rotation = rLeg;
    body.position.set(x, y);
    drawFace(open, smile);
    bang.visible = state === "alarmed";
    bang.scale.set(1 + (motion ? 0.15 * Math.abs(s(10)) : 0));
  }

  const api: Character = {
    id: spec.id,
    view: root,
    get state() { return state; },
    setState(s) { state = s; },
    setMoving(m) { moving = m; },
    setFacing(dx) { if (Math.abs(dx) > 0.5) { facing = dx > 0 ? 1 : -1; body.scale.x = facing; item.position.x = 16 * facing; } },
    setBubble(text) {
      bubble.removeChildren().forEach((c) => c.destroy());
      bubble.visible = !!text;
      if (!text) return;
      const label = new Text({ text, style: new TextStyle({ ...font(11, 0x222222), wordWrap: true, wordWrapWidth: 150 }) });
      label.anchor.set(0.5, 1);
      const w = label.width + 14, h = label.height + 10;
      const bg = new Graphics().roundRect(-w / 2, -h, w, h, 8).fill({ color: 0xffffff, alpha: 0.96 }).stroke({ width: 1, color: 0x999999 })
        .poly([-5, 0, 5, 0, 0, 7]).fill(0xffffff);
      label.position.set(0, -5);
      bubble.addChild(bg, label);
      bubble.position.set(0, -92);
    },
    setCarry(label) {
      item.removeChildren().forEach((c) => c.destroy());
      item.visible = !!label;
      if (!label) return;
      if (label === "plate") item.addChild(new Graphics().ellipse(0, 0, 14, 4).fill(0xffffff).stroke({ width: 1.5, color: 0x999999 }).circle(0, -5, 5).fill(0xd4881f));
      else if (label === "dish") item.addChild(new Graphics().ellipse(0, 0, 16, 4).fill(0xc9c9c9).poly(domePoints(0, 0, 13)).fill(0xe8e8e8).circle(0, -14, 2.5).fill(0xaaaaaa));
      else {
        item.addChild(new Graphics().roundRect(-10, -26, 20, 26, 2).fill(0x8a5a3c).rect(-10, -26, 4, 26).fill(0x5d3a24));
        const spine = new Text({ text: label.replace(/\.[a-z]+$/i, "").slice(0, 14), style: font(7, 0xffffff, true) });
        spine.anchor.set(0.5); spine.rotation = -Math.PI / 2; spine.position.set(2, -13);
        item.addChild(spine);
      }
    },
    setSelected(on) { ring.visible = on; },
    setMotion(on) { motion = on; if (!on) { body.position.set(0, 0); legL.rotation = legR.rotation = 0; } },
    tick(dt) { pose(dt); },
    destroy() { root.destroy({ children: true }); },
  };
  return api;
};

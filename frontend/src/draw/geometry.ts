/** The shape of a circuit, unrolling it, and what is lost and gained on it. No drawing here. */
import { byMetre, clamp, MARGIN, type Range, type Values } from "./scale.ts";

/** A braking zone, as `/sessions/{uid}/zones` sends it. */
export interface Zone {
  number: number;
  start_m: number;
  slowest_m: number;
  end_m: number;
}

/** A stretch of the lap with its own look on the map: `loss` is thick, `gain` is thin. */
export interface Part {
  from: number;
  to: number;
  kind: "loss" | "gain";
}

// ---------- lost and gained

const WINDOW = 192;
const SHORTEST = 64;
const PER_METRE = 0.175;

const GREY = 0;
const LOSS = 1;
const GAIN = -1;
const MISSING = 2;

/** Joins metres of the same kind. A part ends where the next one starts, so they touch. */
function partsOf(kinds: Int8Array): Part[] {
  const parts: Part[] = [];
  for (let from = 0, to = 0; from < kinds.length; from = to) {
    while (to < kinds.length && kinds[to] === kinds[from]) to++;
    if (kinds[from] !== LOSS && kinds[from] !== GAIN) continue;
    const touches = to < kinds.length && kinds[to] !== MISSING;
    parts.push({ from, to: touches ? to : to - 1, kind: kinds[from] === LOSS ? "loss" : "gain" });
  }
  return parts;
}

/**
 * Where a lap loses and gains time against another (design 5.4). `gapMs` is the running
 * difference; plus means the lap is behind. "Loss" is where it grows by more than 0.175 ms
 * per metre over 192 m. Parts shorter than 64 m take the kind before them. `step` is the
 * distance between the places looked at. At every metre, the noise of a real lap makes many
 * tiny parts, and joining them draws a clear gain of 88 m as lost (Bahrain).
 */
export function lostAndGained(metres: Values, gapMs: Values, step = 8): Part[] {
  const gap = byMetre(metres, gapMs);
  const n = gap.length;
  const kinds = new Int8Array(n);

  // At the ends of the lap and at missing metres, the 192 m get shorter.
  const next = new Int32Array(n).fill(n); // first known metre from here on
  const before = new Int32Array(n).fill(-1); // last known metre up to here
  for (let i = 0; i < n; i++) before[i] = Number.isNaN(gap[i]) ? (i ? before[i - 1] : -1) : i;
  for (let i = n - 1; i >= 0; i--) next[i] = Number.isNaN(gap[i]) ? (i < n - 1 ? next[i + 1] : n) : i;
  for (let i = 0; i < n; i += step) {
    const a = next[Math.max(0, i - WINDOW / 2)];
    const b = before[Math.min(n - 1, i + WINDOW / 2)];
    const slope = b > a ? (gap[b] - gap[a]) / (b - a) : 0;
    kinds.fill(slope > PER_METRE ? LOSS : slope < -PER_METRE ? GAIN : GREY, i, i + step);
  }
  for (let from = 0, to = 0; from < n; from = to) {
    while (to < n && kinds[to] === kinds[from]) to++;
    if (from && to - from < SHORTEST) kinds.fill(kinds[from - 1], from, to);
  }
  for (let i = 0; i < n; i++) if (Number.isNaN(gap[i])) kinds[i] = MISSING;
  return partsOf(kinds);
}

/**
 * For a lap alone: `loss` (thick) where it brakes above 5 %, `gain` (thin) at 95 % throttle
 * or more. Both go from 0 to 1, as in the trace.
 */
export function brakingAndThrottle(metres: Values, brake: Values, throttle: Values): Part[] {
  const brakes = byMetre(metres, brake);
  const throttles = byMetre(metres, throttle);
  const kinds = new Int8Array(brakes.length);
  for (let i = 0; i < kinds.length; i++) {
    if (Number.isNaN(brakes[i]) && Number.isNaN(throttles[i])) kinds[i] = MISSING;
    else if (brakes[i] > 0.05) kinds[i] = LOSS;
    else if (throttles[i] >= 0.95) kinds[i] = GAIN;
  }
  return partsOf(kinds);
}

// ---------- the road

/** The circuit, metre by metre. */
export interface Road {
  /** Number of metres, with metre 0. */
  count: number;
  /** Length of the step to each metre, and its direction in radians, without jumps. */
  length: Float64Array;
  heading: Float64Array;
  /** 1 where the lap has no place. It isn't drawn there. */
  missing: Uint8Array;
}

/** Fills missing places with a straight line. Only to go on after a gap: it's never drawn. */
export function bridge(line: Float64Array): void {
  let known = -1;
  for (let i = 0; i <= line.length; i++) {
    if (i < line.length && Number.isNaN(line[i])) continue;
    const start = known < 0 ? line[i] : line[known];
    const end = i < line.length ? line[i] : start;
    for (let k = known + 1; k < i; k++) line[k] = start + ((end - start) * (k - known)) / (i - known);
    known = i;
  }
}

/**
 * `last` is the last metre of the lap, so that a road without its last metres is as long as
 * the others. The result is `null` when the lap has no places at all.
 */
export function makeRoad(metres: Values, x: Values, z: Values, last = 0): Road | null {
  const [right, down] = [x, z].map((values) => {
    const known = byMetre(metres, values);
    const line = new Float64Array(Math.max(known.length, Math.round(last) + 1)).fill(NaN);
    line.set(known);
    return line;
  });
  const count = right.length;
  const missing = Uint8Array.from(right, (v, i) => +(Number.isNaN(v) || Number.isNaN(down[i])));
  if (count < 2 || missing.every(Boolean)) return null;
  bridge(right);
  bridge(down);
  const length = new Float64Array(count);
  const heading = new Float64Array(count);
  let before: number | null = null;
  for (let i = 1; i < count; i++) {
    const dx = right[i] - right[i - 1];
    const dz = down[i] - down[i - 1];
    length[i] = Math.hypot(dx, dz);
    if (length[i] > 0) {
      let angle = Math.atan2(dz, dx);
      if (before === null) heading.fill(angle, 0, i);
      else angle -= 2 * Math.PI * Math.round((angle - before) / (2 * Math.PI));
      before = angle;
    }
    heading[i] = before ?? 0;
  }
  return { count, length, heading, missing };
}

/** Whether two roads are drawn the same, also when a page made its arrays again. */
export const sameRoad = (a: Road, b: Road): boolean =>
  a === b ||
  (a.count === b.count && a.heading.every((angle, i) => angle === b.heading[i] && a.length[i] === b.length[i]));

/** Places of a road in metres: x goes right, y goes down. */
export interface Shape {
  x: Float64Array;
  y: Float64Array;
}

/**
 * The road unrolled from 0 (the circuit) to 1 (a straight line to the right). Flat, a metre
 * is a metre of lap distance. The driven way isn't: at Bahrain it is 1 % shorter.
 */
export function unroll(road: Road, flat: number): Shape {
  const x = new Float64Array(road.count);
  const y = new Float64Array(road.count);
  for (let i = 1; i < road.count; i++) {
    const angle = road.heading[i] * (1 - flat);
    const length = road.length[i] + (1 - road.length[i]) * flat;
    x[i] = x[i - 1] + length * Math.cos(angle);
    y[i] = y[i - 1] + length * Math.sin(angle);
  }
  return { x, y };
}

/** Left, right, top and bottom. */
export type Box = readonly [number, number, number, number];

export function boxOf(shape: Shape, [from, to]: Range): Box {
  let [left, right, top, bottom] = [Infinity, -Infinity, Infinity, -Infinity];
  const end = Math.min(shape.x.length - 1, Math.floor(to));
  for (let i = Math.max(0, Math.ceil(from)); i <= end; i++) {
    left = Math.min(left, shape.x[i]);
    right = Math.max(right, shape.x[i]);
    top = Math.min(top, shape.y[i]);
    bottom = Math.max(bottom, shape.y[i]);
  }
  return [left, right, top, bottom];
}

/** A box between two others: at 0 the first, at 1 the second. */
export const between = (a: Box, b: Box, share: number): Box =>
  [0, 1, 2, 3].map((i) => a[i] + (b[i] - a[i]) * share) as unknown as Box;

/** Pixels per metre, the same both ways, and where the box starts. */
export interface View {
  perMetre: number;
  left: number;
  top: number;
}

/** Puts a box in the middle of a drawing. */
export function fit(
  [left, right, top, bottom]: Box,
  width: number,
  height: number,
  room: { left: number; right: number; y: number },
): View {
  const w = Math.max(10, width - room.left - room.right);
  const h = Math.max(10, height - 2 * room.y);
  const perMetre = Math.min(w / Math.max(1, right - left), h / Math.max(1, bottom - top));
  return {
    perMetre,
    left: room.left + (w - (right - left) * perMetre) / 2 - left * perMetre,
    top: (height - (bottom - top) * perMetre) / 2 - top * perMetre,
  };
}

/** Room around the circuit for the zone numbers. Unrolled, it is the margin of the charts. */
const AROUND = 41;
export const roomFor = (flat: number) => ({
  left: AROUND + (MARGIN.left - AROUND) * flat,
  right: AROUND + (MARGIN.right - AROUND) * flat,
  y: AROUND * (1 - flat),
});

export function toPixels(shape: Shape, view: View): Shape {
  return {
    x: shape.x.map((v) => view.left + v * view.perMetre),
    y: shape.y.map((v) => view.top + v * view.perMetre),
  };
}

/** The nearest metre of the road to a pixel, or `null` when it is more than `reach` away. */
export function nearestMetre(
  pixels: Shape,
  road: Road,
  x: number,
  y: number,
  [from, to]: Range,
  reach = 50,
): number | null {
  let nearest: number | null = null;
  let best = reach * reach;
  const end = Math.min(road.count - 1, Math.floor(to));
  for (let i = Math.max(0, Math.ceil(from)); i <= end; i++) {
    const distance = (pixels.x[i] - x) ** 2 + (pixels.y[i] - y) ** 2;
    if (distance <= best && !road.missing[i]) {
      best = distance;
      nearest = i;
    }
  }
  return nearest;
}

// ---------- zone numbers

export type Offset = readonly [dx: number, dy: number];

/**
 * Where to put the numbers of the zones beside the road: not on it, not on each other and
 * inside the drawing, where that can be avoided. `metres` are the places they belong to.
 * `line` is the width of the road.
 */
export function placeNumbers(
  pixels: Shape,
  heading: Float64Array,
  metres: readonly number[],
  size: { width: number; height: number; radius: number; line: number },
  taken: readonly Offset[] = [],
): Offset[] {
  const { width, height, radius, line } = size;
  const near = radius + line / 2 + 5;
  const middle = [width / 2, height / 2];
  // Every 3 px of road is enough to know what a number would cover.
  const road: number[] = [];
  for (let i = 0; i < pixels.x.length; i++) {
    const [x, y] = [pixels.x[i], pixels.y[i]];
    if (x < -40 || y < -40 || x > width + 40 || y > height + 40) continue;
    const n = road.length;
    if (!n || Math.hypot(x - road[n - 2], y - road[n - 1]) >= 3) road.push(x, y);
  }

  const placed: (Offset | null)[] = metres.map(() => null);
  const best = (index: number): Offset => {
    const [px, py] = [pixels.x[metres[index]], pixels.y[metres[index]]];
    const side = heading[metres[index]] + Math.PI / 2;
    let lowest = Infinity;
    let result: Offset = [0, -near];
    for (let turn = 0; turn < 16; turn++) {
      const angle = side + (turn * Math.PI) / 8;
      const [ux, uy] = [Math.cos(angle), Math.sin(angle)];
      const beside = Math.abs(Math.cos((turn * Math.PI) / 8));
      const outward = (px - middle[0]) * ux + (py - middle[1]) * uy >= 0;
      for (const distance of [near, near + 7, near + 15, near + 26]) {
        const [x, y] = [px + ux * distance, py + uy * distance];
        let cost = (distance - near) * 0.4 + (1 - beside) * 8 + (outward ? 0 : 4);
        const edge = radius + 1;
        cost += 20 * Math.max(0, edge - x, edge - y, x + edge - width, y + edge - height);
        const others = placed.map(
          (o, i) => o && i !== index && [pixels.x[metres[i]] + o[0], pixels.y[metres[i]] + o[1]],
        );
        for (const other of [...others, ...taken]) {
          if (!other) continue;
          cost += 20 * Math.max(0, 2 * radius + 4 - Math.hypot(x - other[0], y - other[1]));
        }
        if (cost >= lowest) continue;
        let clear = Infinity;
        for (let i = 0; i < road.length; i += 2) {
          const d = (x - road[i]) ** 2 + (y - road[i + 1]) ** 2;
          if (d < clear) clear = d;
        }
        cost += 10 * Math.max(0, radius + line / 2 + 2 - Math.sqrt(clear));
        if (cost < lowest) {
          lowest = cost;
          result = [ux * distance, uy * distance];
        }
      }
    }
    return result;
  };
  // Twice: the first numbers were placed without knowing the later ones.
  for (let round = 0; round < 2; round++)
    for (let i = 0; i < metres.length; i++) placed[i] = best(i);
  return placed as Offset[];
}

// ---------- small outlines

/** Points `[x, z]` in metres, as `/circuits` sends them. */
export type Points = readonly (readonly [number, number])[];

/** Width and height of an outline, in metres. */
export function outlineSize(points: Points): [width: number, height: number] {
  if (!points.length) return [0, 0];
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  return [Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)];
}

/** The scale at which every one of these outlines fits, in pixels per metre. */
export const commonScale = (outlines: readonly Points[], width: number, height: number): number =>
  Math.min(...outlines.map(outlineSize).map(([w, h]) => Math.min(width / (w || 1), height / (h || 1))));

/** The `d` of a closed outline around 0, 0. */
export function outlinePath(points: Points, perMetre: number): string {
  if (points.length < 2) return "";
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  const x0 = (Math.min(...xs) + Math.max(...xs)) / 2;
  const y0 = (Math.min(...ys) + Math.max(...ys)) / 2;
  const at = ([x, y]: readonly [number, number]) =>
    `${((x - x0) * perMetre).toFixed(1)} ${((y - y0) * perMetre).toFixed(1)}`;
  return `M${points.map(at).join("L")}Z`;
}

/** The share of the way at a time, slow at the end, or slow at both ends. */
export const slowEnd = (share: number) => 1 - (1 - clamp(share, 0, 1)) ** 3;
export const slowBothEnds = (share: number) => {
  const s = clamp(share, 0, 1);
  return s < 0.5 ? 4 * s ** 3 : 1 - (2 - 2 * s) ** 3 / 2;
};

/** Two laps driven again: where each car is at a moment, zones and texts. No drawing here. */
import { metres, seconds } from "../format.ts";
import { bridge } from "./geometry.ts";
import { byMetre, clamp, type Range, type Values } from "./scale.ts";

/** What the replay reads from a trace. Places are the metres of the lap, NaN is unknown. */
export interface Line {
  /** Milliseconds since the start line as recorded, only for the time difference. */
  recorded: Float64Array;
  /** The same without gaps and never going back, for moving the car. */
  time: Float64Array;
  x: Float64Array;
  z: Float64Array;
  /** The first and last metre with data. */
  known: Range;
  /** The car's first metre in the replay. */
  first: number;
}

interface Channels {
  distance_m: Values;
  time_ms: Values;
  x: Values;
  z: Values;
}

/** No car is this fast, in metres per ms (430 km/h). */
const TOO_FAST = 0.12;

/**
 * Without two known times or places the result is `null`. Where this lap has no place, it
 * takes the one of `other`: a straight line over a long gap would leave the road.
 */
export function makeLine(lap: Channels, other?: Channels | null): Line | null {
  const recorded = byMetre(lap.distance_m, lap.time_ms);
  const from = recorded.findIndex((ms) => !Number.isNaN(ms));
  let to = recorded.length - 1;
  while (to > from && Number.isNaN(recorded[to])) to--;
  if (from < 0 || to <= from) return null;

  const [x, z] = (["x", "z"] as const).map((side) => {
    const line = new Float64Array(to + 1).fill(NaN);
    line.set(byMetre(lap.distance_m, lap[side]).subarray(0, to + 1));
    const others = other && byMetre(other.distance_m, other[side]);
    if (others) for (let i = 0; i <= to; i++) if (Number.isNaN(line[i])) line[i] = others[i] ?? NaN;
    return line;
  });
  if (x.every(Number.isNaN) || z.every(Number.isNaN)) return null;
  bridge(x);
  bridge(z);

  const time = recorded.slice(0, to + 1);
  // A race can start from a place after the line: then the car stands there until its first
  // time. Otherwise the recording began late, and the car goes evenly to where it is known.
  const stands = from > time[from] * TOO_FAST;
  if (!stands) time[0] = from ? 0 : time[0];
  bridge(time);
  // The last metre is the lap time, which can be some ms before the one of the metre before.
  for (let i = to - 1; i >= 0; i--) time[i] = Math.min(time[i], time[i + 1]);
  return { recorded, time, x, z, known: [from, to], first: stands ? from : 0 };
}

/** The value between two metres. A missing one at either side gives NaN. */
export function valueBetween(values: Float64Array, metre: number): number {
  const a = clamp(Math.floor(metre), 0, values.length - 1);
  const share = metre - a;
  return share > 0 && a + 1 < values.length ? values[a] + (values[a + 1] - values[a]) * share : values[a];
}

/** Where the car is at a moment. Before its start and after its end, it stands there. */
export function metreAt({ time, first }: Line, ms: number): number {
  let [a, b] = [first, time.length - 1];
  if (ms <= time[a]) return a;
  if (ms >= time[b]) return b;
  while (b - a > 1) {
    const middle = (a + b) >> 1;
    if (time[middle] <= ms) a = middle;
    else b = middle;
  }
  return a + (ms - time[a]) / (time[b] - time[a]);
}

/** The direction of the car in radians, over some metres so that it doesn't tremble. */
export function directionAt({ x, z }: Line, metre: number, reach = 12): number {
  const a = clamp(metre - reach, 0, x.length - 1);
  const b = clamp(metre + reach, 0, x.length - 1);
  return Math.atan2(valueBetween(z, b) - valueBetween(z, a), valueBetween(x, b) - valueBetween(x, a));
}

/** The shortest turn from one direction to another. */
export const turnTo = (from: number, to: number): number => {
  const turn = (to - from) % (2 * Math.PI);
  return turn > Math.PI ? turn - 2 * Math.PI : turn < -Math.PI ? turn + 2 * Math.PI : turn;
};

/** The running difference at one place of the circuit, plus is behind. `null` when unknown. */
export function gapAt(lap: Line, reference: Line, metre: number): number | null {
  if (metre > lap.known[1] || metre > reference.known[1]) return null;
  const gap = valueBetween(lap.recorded, metre) - valueBetween(reference.recorded, metre);
  // Rounded like the server's running gap, so that both show the same number.
  return Number.isNaN(gap) ? null : Math.round(gap * 10) / 10;
}

/**
 * The difference in words. `apart` is the way between the cars in metres. A reference that
 * has finished waits `atLine`. It always finishes: the server compares with full laps only.
 */
export function gapText(
  gapMs: number | null,
  apart: number,
  reference: string,
  atLine = false,
): [time: string, words: string] {
  if (gapMs === null) return [seconds(null), "Not known here: a lap has no data at this place"];
  const time = `${seconds(gapMs)} s`;
  if (Math.abs(gapMs) < 5) return [time, `level with ${reference}`];
  const side = gapMs > 0 ? "behind" : "ahead of";
  if (atLine && Math.abs(apart) < 0.5) return [time, `${side} ${reference} at the line`];
  return [time, `${metres(Math.abs(apart))} ${side} ${reference}${atLine ? ", which is at the line" : ""}`];
}

/** The piece of a zone that the replay goes through. */
export interface Stretch {
  number: number;
  from: number;
  to: number;
}

export function stretches(
  zones: readonly { number: number; start_m: number; end_m: number }[],
  [from, to]: Range,
): Stretch[] {
  return zones
    .map((zone) => ({ number: zone.number, from: Math.max(from, zone.start_m), to: Math.min(to, zone.end_m) }))
    .filter((zone) => zone.to - zone.from >= 1);
}

/** The zone at a metre, or the nearest one. */
export function zoneAt(zones: readonly Stretch[], metre: number): Stretch | undefined {
  const away = (zone: Stretch) => Math.max(zone.from - metre, metre - zone.to, 0);
  // At the border of two zones, it is the one that starts there.
  return zones.reduce<Stretch | undefined>((best, zone) => (best && away(best) < away(zone) ? best : zone), undefined);
}

/** After the last zone comes the first one. */
export const nextZone = (zones: readonly Stretch[], metre: number): Stretch | undefined =>
  zones.find((zone) => zone.from > metre + 1) ?? zones[0];

/** First back to the start of this zone, and from there to the one before. */
export const previousZone = (zones: readonly Stretch[], metre: number): Stretch | undefined =>
  zones.filter((zone) => zone.from < metre - 30).at(-1) ?? zones.at(-1);

export interface Rect {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

export const inside = (r: Rect, x: number, y: number): boolean =>
  x >= r.left && x <= r.right && y >= r.top && y <= r.bottom;

/**
 * Where the way from `from` to a car outside leaves the free part of the picture, and its
 * direction in radians. `from` is inside.
 */
export function edgeArrow(free: Rect, from: readonly [number, number], to: readonly [number, number]) {
  const [dx, dy] = [to[0] - from[0], to[1] - from[1]];
  const share = Math.min(
    1,
    dx ? ((dx > 0 ? free.right : free.left) - from[0]) / dx : Infinity,
    dy ? ((dy > 0 ? free.bottom : free.top) - from[1]) / dy : Infinity,
  );
  return { x: from[0] + dx * share, y: from[1] + dy * share, angle: Math.atan2(dy, dx) };
}

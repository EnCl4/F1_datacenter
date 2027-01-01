/**
 * The live page of Assetto Corsa (feature 013, design 4.3 and 5.5): its messages, and the rules
 * that need no page: the warnings, the shades of the tyres and the places on the map.
 *
 * Times in ms, distances in m, temperatures in °C, pressure in psi, fuel in litres and laps,
 * shares in %. Four tyres are front left, front right, rear left, rear right. `null` is "not
 * available", never a 0. No JSX here: `npm test` loads this file.
 */
import { MISSING, number } from "../format.ts";
import { DriveClock, known, NOTHING, type LiveState, type StateMessage } from "./types.ts";
import type { Warning } from "./warnings.ts";

type Num = number | null;
export type Point = [number, number];

export type AcKind = "race" | "practice" | "qualifying";

export interface AcCorner {
  name: string | null;
  from_m: number;
  to_m: number;
}

export interface AcDrive {
  uid: string;
  game: "assetto_corsa";
  kind: AcKind | null;
  track: string | null;
  car: string | null;
  length_m: Num;
  laps_total: Num;
  /** [x, z] of the circuit. */
  shape: Point[] | null;
  shape_from: "game" | "lap" | null;
  /** Whether the ends of the shape belong together. */
  shape_closed: boolean | null;
  corners: AcCorner[] | null;
  addon: "running" | "missing" | "other_version" | null;
}

export interface AcFast {
  /** Seconds of driving. */
  t: Num;
  lap: Num;
  lap_ms: Num;
  dist: Num;
  x: Num;
  z: Num;
  delta_ms: Num;
  expect_ms: Num;
  counts: boolean | null;
  /** "first_lap", "off_track", "pit", "incomplete". */
  why_not: string | null;
  /** 0 track, 1 pit lane, 2 pit box. */
  pit: Num;
  sector: Num;
  /** One for each sector of the circuit; a sector that isn't done yet is null. */
  sectors: Num[] | null;
  brake: Num;
  pos: Num;
  paused: boolean;
}

export interface AcTyre {
  in_c: Num;
  mid_c: Num;
  out_c: Num;
  core_c: Num;
  psi: Num;
  wear: Num;
}

export interface AcCar {
  tyres: AcTyre[] | null;
  /** As the game names it, such as "Slick Medium (M)". */
  tyre: string | null;
  tyre_age: Num;
  fuel_l: Num;
  fuel_laps: Num;
  /** In a race: laps more than needed to the finish. Below 0, so many are missing. */
  fuel_spare: Num;
  fuel_off: boolean | null;
  bias: Num;
  /** Five values of a scale that isn't known, without names of parts. */
  damage: Num[] | null;
  air_c: Num;
  track_c: Num;
  grip: Num;
}

export interface AcLap {
  lap: number;
  ms: Num;
  sectors: Num[] | null;
  counts: boolean | null;
  why_not: string | null;
  tyre: string | null;
  age: Num;
  pos: Num;
  /** Time in the pit box, in seconds. */
  stop_s: Num;
}

export interface AcReference {
  ms: Num;
  /** "lap 2 of this drive" or "lap 3 on 5 December". */
  from: string | null;
  sectors: Num[] | null;
  differs: string[];
}

export interface AcRace {
  place: Num;
  place_at: "line" | "live" | null;
  start_place: Num;
  finished: boolean;
  reference: AcReference | null;
}

/** The last message of each kind. A new `uid` sets all the others back to null. */
export interface AcState {
  drive: AcDrive | null;
  fast: AcFast | null;
  car: AcCar | null;
  race: AcRace | null;
  laps: AcLap[] | null;
}

export const AC_NOTHING: AcState = { drive: null, fast: null, car: null, race: null, laps: null };

// --- the messages ---------------------------------------------------------------------------

type Raw = Record<string, unknown>;

const isObject = (value: unknown): value is Raw =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const list = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);
const num = (value: unknown): Num => (typeof value === "number" && Number.isFinite(value) ? value : null);
const text = (value: unknown): string | null => (typeof value === "string" && value ? value : null);
const flag = (value: unknown): boolean | null => (typeof value === "boolean" ? value : null);
const oneOf = <T extends string>(value: unknown, options: readonly T[]): T | null =>
  options.includes(value as T) ? (value as T) : null;
const numbers = (value: unknown): Num[] | null => (Array.isArray(value) ? value.map(num) : null);
const named = (from: Raw, names: string) =>
  Object.fromEntries(names.split(" ").map((name) => [name, num(from[name])]));

const points = (value: unknown): Point[] | null =>
  Array.isArray(value)
    ? (value.filter((p) => Array.isArray(p) && num(p[0]) !== null && num(p[1]) !== null) as Point[])
    : null;

const SHAPES = {
  drive: (raw: unknown): AcDrive | null => {
    if (!isObject(raw)) return null;
    return {
      uid: String(raw.uid ?? ""),
      game: "assetto_corsa",
      kind: oneOf(raw.kind, ["race", "practice", "qualifying"]),
      track: text(raw.track),
      car: text(raw.car),
      length_m: num(raw.length_m),
      laps_total: num(raw.laps_total),
      shape: points(raw.shape),
      shape_from: oneOf(raw.shape_from, ["game", "lap"]),
      shape_closed: flag(raw.shape_closed),
      corners: Array.isArray(raw.corners)
        ? raw.corners
            .filter(isObject)
            .filter((c) => num(c.from_m) !== null && num(c.to_m) !== null)
            .map((c) => ({ name: text(c.name), from_m: c.from_m as number, to_m: c.to_m as number }))
        : null,
      addon: oneOf(raw.addon, ["running", "missing", "other_version"]),
    };
  },
  fast: (raw: unknown): AcFast | null => {
    if (!isObject(raw)) return null;
    return {
      ...(named(raw, "t lap lap_ms dist x z delta_ms expect_ms pit sector brake pos") as unknown as AcFast),
      counts: flag(raw.counts),
      why_not: text(raw.why_not),
      sectors: numbers(raw.sectors),
      paused: raw.paused === true,
    };
  },
  car: (raw: unknown): AcCar | null => {
    if (!isObject(raw)) return null;
    const tyres = Array.isArray(raw.tyres) ? raw.tyres : null;
    return {
      ...(named(raw, "tyre_age fuel_l fuel_laps fuel_spare bias air_c track_c grip") as unknown as AcCar),
      tyres: tyres && [0, 1, 2, 3].map(
        (i) => named(isObject(tyres[i]) ? (tyres[i] as Raw) : {}, "in_c mid_c out_c core_c psi wear") as unknown as AcTyre,
      ),
      tyre: text(raw.tyre),
      fuel_off: flag(raw.fuel_off),
      damage: numbers(raw.damage),
    };
  },
  race: (raw: unknown): AcRace | null => {
    if (!isObject(raw)) return null;
    const reference = raw.reference;
    return {
      place: num(raw.place),
      place_at: oneOf(raw.place_at, ["line", "live"]),
      start_place: num(raw.start_place),
      finished: raw.finished === true,
      reference: isObject(reference)
        ? {
            ms: num(reference.ms),
            from: text(reference.from),
            sectors: numbers(reference.sectors),
            differs: list(reference.differs).filter((d): d is string => typeof d === "string"),
          }
        : null,
    };
  },
  laps: (raw: unknown): AcLap[] =>
    list(raw)
      .filter(isObject)
      .map((lap) => ({
        lap: num(lap.lap) ?? 0,
        ms: num(lap.ms),
        sectors: numbers(lap.sectors),
        counts: flag(lap.counts),
        why_not: text(lap.why_not),
        tyre: text(lap.tyre),
        age: num(lap.age),
        pos: num(lap.pos),
        stop_s: num(lap.stop_s),
      })),
};

export type AcKindOfMessage = keyof typeof SHAPES;

export const isAcKind = (kind: string): kind is AcKindOfMessage => kind in SHAPES;

/** A message of this game in the shape above; null for one that it doesn't have. */
export function normalizeAc<K extends AcKindOfMessage>(kind: K, raw: unknown): ReturnType<(typeof SHAPES)[K]> {
  return SHAPES[kind](raw) as ReturnType<(typeof SHAPES)[K]>;
}

// --- the warnings (design 5.5, numbers 1 to 3) ----------------------------------------------

const DAMAGE_STEP = 1;
const DAMAGE_SHOWN_MS = 20_000;
const FUEL_FROM = -0.1;
const FUEL_UNTIL = 0.1;
/** Differences such as 2.3 − 1.3 are compared with limits; this takes their last digits. */
const DUST = 1e-9;

/** What the drive's clock is told in a pause: it stands still. */
const PAUSED: LiveState = { ...NOTHING, state: { state: "silent" } as StateMessage };

/**
 * One for as long as the page is open; `update` with every message. The most important first.
 * The time comes in from outside.
 */
export class AcWarnings {
  private readonly clock = new DriveClock();
  private uid: string | null = null;
  /** What each value of damage was when it was last new. */
  private damage: Num[] = [];
  private hit_at: number | null = null;
  private fuel = false;
  /** The lap that doesn't count because of off track. */
  private off_lap: number | null = null;

  update(message: StateMessage | null, ac: AcState, now_ms: number): Warning[] {
    const now = this.clock.tick(ac.fast?.paused ? PAUSED : { ...NOTHING, state: message }, now_ms);
    const uid = ac.drive?.uid ?? null;
    if (uid !== this.uid) {
      this.uid = uid;
      this.damage = [];
      this.hit_at = this.off_lap = null;
      this.fuel = false;
    }
    const status = message?.state;
    if (!ac.drive || status === "waiting" || status === "no_recorder") return [];
    return [this.newDamage(ac, now), this.fuelShort(ac), this.offTrack(ac)].filter((w) => w !== null);
  }

  private newDamage(ac: AcState, now: number): Warning | null {
    ac.car?.damage?.forEach((value, i) => {
      if (!known(value)) return;
      const before = this.damage[i];
      // Also after a repair, and for the first value seen: that damage isn't new.
      if (!known(before) || value < before) this.damage[i] = value;
      else if (value - before >= DAMAGE_STEP - DUST) {
        this.damage[i] = value;
        this.hit_at = now;
      }
    });
    if (this.hit_at !== null && now - this.hit_at >= DAMAGE_SHOWN_MS) this.hit_at = null;
    return this.hit_at === null ? null : { id: "damage", icon: "warn", title: "New damage", detail: "" };
  }

  private fuelShort(ac: AcState): Warning | null {
    const spare = ac.car?.fuel_spare;
    if (!known(spare)) {
      this.fuel = false;
      return null;
    }
    this.fuel = this.fuel ? spare < FUEL_UNTIL - DUST : spare <= FUEL_FROM + DUST;
    if (!this.fuel) return null;
    // Between the two limits it can be just above 0.
    const detail = spare > -0.05 ? "only just enough" : `${number(-spare, 1)} laps short`;
    return { id: "fuel", icon: "warn", title: "Fuel", detail };
  }

  private offTrack(ac: AcState): Warning | null {
    const fast = ac.fast;
    const lap = fast?.lap ?? null;
    if (fast?.counts === false && fast.why_not === "off_track" && lap !== null) this.off_lap = lap;
    // Until the next lap, whatever else the rule says about this one later.
    if (this.off_lap !== lap) this.off_lap = null;
    if (this.off_lap === null) return null;
    return { id: "lap", icon: "warn", title: "This lap doesn't count", detail: "off the track" };
  }
}

// --- laps and tyres -------------------------------------------------------------------------

/** The quickest lap of this drive that counts. */
export function bestAcLap(laps: readonly AcLap[] | null | undefined): AcLap | null {
  let best: AcLap | null = null;
  for (const lap of laps ?? []) {
    if (lap.counts === true && known(lap.ms) && (!best || lap.ms < best.ms!)) best = lap;
  }
  return best;
}

/**
 * How strong the shade of a tyre's temperature is. It only follows the number: the right range
 * of a tyre isn't known (R2.7).
 */
export function shade(celsius: Num): 1 | 2 | 4 | null {
  if (!known(celsius)) return null;
  return celsius < 85 ? 1 : celsius < 95 ? 2 : 4;
}

export const degrees = (celsius: Num): string => (known(celsius) ? `${number(celsius)}°` : MISSING);

// --- the map --------------------------------------------------------------------------------

const MAP_POINTS = 1500;

/** Fewer points of a long line, with its last one. */
export function thinShape(shape: readonly Point[], most = MAP_POINTS): Point[] {
  const every = Math.max(1, Math.ceil(shape.length / most));
  const found = shape.filter((_, i) => i % every === 0);
  const last = shape.at(-1);
  if (last && found.at(-1) !== last) found.push(last);
  return found;
}

export interface MapView {
  x: (value: number) => number;
  y: (value: number) => number;
  /** The shape in pixels. */
  points: Point[];
  path: string;
}

/** The circuit in a box of pixels, x to the right and z down, with room around it for names. */
export function mapView(
  shape: readonly Point[] | null,
  closed: boolean,
  width: number,
  height: number,
  margin = 28,
): MapView | null {
  if (!shape || shape.length < 3 || width <= 2 * margin || height <= 2 * margin) return null;
  const line = thinShape(shape);
  let [left, right, top, bottom] = [Infinity, -Infinity, Infinity, -Infinity];
  for (const [px, pz] of line) {
    [left, right, top, bottom] = [Math.min(left, px), Math.max(right, px), Math.min(top, pz), Math.max(bottom, pz)];
  }
  const scale = Math.min((width - 2 * margin) / (right - left || 1), (height - 2 * margin) / (bottom - top || 1));
  const x = (value: number) => width / 2 + (value - (left + right) / 2) * scale;
  const y = (value: number) => height / 2 + (value - (top + bottom) / 2) * scale;
  const points = line.map(([px, pz]): Point => [x(px), y(pz)]);
  const path = "M" + points.map(([a, b]) => `${a.toFixed(1)} ${b.toFixed(1)}`).join("L") + (closed ? "Z" : "");
  return { x, y, points, path };
}

/** The place at a share of the way along a line, and the direction of the line there. */
export function pointAt(points: readonly Point[], closed: boolean, share: number): { at: Point; along: Point } {
  const line = closed ? [...points, points[0]] : points;
  const lengths = line.slice(1).map((p, i) => Math.hypot(p[0] - line[i][0], p[1] - line[i][1]));
  let left = lengths.reduce((a, b) => a + b, 0) * Math.max(0, Math.min(1, share));
  let i = 0;
  while (i < lengths.length - 1 && (left > lengths[i] || !lengths[i])) left -= lengths[i++];
  const [from, to] = [line[i], line[i + 1] ?? line[i]];
  const long = lengths[i] || 1;
  const f = Math.max(0, Math.min(1, left / long));
  return {
    at: [from[0] + (to[0] - from[0]) * f, from[1] + (to[1] - from[1]) * f],
    along: [(to[0] - from[0]) / long, (to[1] - from[1]) / long],
  };
}

export interface MapName {
  name: string;
  x: number;
  y: number;
  anchor: "start" | "middle" | "end";
  /** The space it takes: left, top, right, bottom. */
  box: [number, number, number, number];
}

const LINE_PX = 18;

/**
 * The names of the corners beside their places. One that would cover the road or another name,
 * or leave the box, is left out.
 */
export function cornerNames(
  corners: readonly AcCorner[] | null,
  length_m: Num,
  view: MapView,
  closed: boolean,
  width: number,
  height: number,
  letter = 8,
): MapName[] {
  const found: MapName[] = [];
  if (!corners || !known(length_m) || length_m <= 0) return found;
  const middle: Point = [width / 2, height / 2];
  for (const corner of corners) {
    if (!corner.name) continue;
    const long = (((corner.to_m - corner.from_m) % length_m) + length_m) % length_m;
    const { at, along } = pointAt(view.points, closed, ((corner.from_m + long / 2) % length_m) / length_m);
    // Across the road, first away from the middle of the map.
    let across: Point = [-along[1], along[0]];
    if (across[0] * (at[0] - middle[0]) + across[1] * (at[1] - middle[1]) < 0) across = [-across[0], -across[1]];
    const wide = corner.name.length * letter;
    let placed: MapName | null = null;
    for (const away of [14, -14, 26, -26]) {
      const [x, y] = [at[0] + across[0] * away, at[1] + across[1] * away];
      const side = across[0] * Math.sign(away);
      const anchor = side > 0.4 ? "start" : side < -0.4 ? "end" : "middle";
      const left = anchor === "start" ? x : anchor === "end" ? x - wide : x - wide / 2;
      const box: MapName["box"] = [left, y - LINE_PX / 2, left + wide, y + LINE_PX / 2];
      if (box[0] < 0 || box[1] < 0 || box[2] > width || box[3] > height) continue;
      if (found.some((n) => box[0] < n.box[2] + 4 && n.box[0] < box[2] + 4 && box[1] < n.box[3] && n.box[1] < box[3])) continue;
      if (view.points.some(([a, b]) => a > box[0] - 5 && a < box[2] + 5 && b > box[1] - 5 && b < box[3] + 5)) continue;
      // The baseline of the text is a little below the middle of its box.
      placed = { name: corner.name, x, y: y + 5, anchor, box };
      break;
    }
    if (placed) found.push(placed);
  }
  return found;
}

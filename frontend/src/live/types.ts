/**
 * The messages of the live page (design 4.3), as `GET /api/live` sends them.
 *
 * Times in ms, gaps in s, distances in m, temperatures in °C, pressure in psi, shares in %.
 * `null` is a value the game doesn't send, or one that isn't known yet: never a 0.
 */

type Num = number | null;

export type LiveStatus = "no_recorder" | "waiting" | "live" | "silent" | "ended";

/**
 * What is wrong: "port": another program has the page's port (`port`). "live_service": the
 * recorder is open, the live service isn't running. "recorder": its window was closed during
 * the drive. "unsupported": packets of another game. "assetto_corsa": a drive of that game is
 * being recorded, which the page doesn't support yet. "incomplete": the drive so far couldn't
 * be read completely. "error": packets fail to be read now, so values may be old.
 */
export type Problem =
  | "port" | "live_service" | "recorder" | "unsupported" | "assetto_corsa" | "incomplete"
  | "error";

export interface StateMessage {
  state: LiveStatus;
  /** Null when nothing is silent. */
  silent_s: Num;
  /** The drive so far is still being read from the recording. */
  reading: boolean;
  /** Not in design 4.3, nor is `port`. */
  problem: Problem | null;
  port: Num;
}

export type DriveKind = "race" | "practice" | "qualifying" | "trial";

export interface DriveMessage {
  uid: string;
  kind: DriveKind | null;
  track: string | null;
  length_m: Num;
  laps_total: Num;
  /** Index of the driver's car in every list of cars. */
  me: Num;
  cars: { name: string | null; number: Num }[];
  shape: [number, number][] | null;
  earlier: {
    engine_c: Num;
    engine_from: string | null;
    stop_loss_s: Num;
    stop_from: string | null;
  } | null;
}

/** x, z, gap to the driver (ahead is positive), pit status (0 on the circuit). */
export type FastCar = [x: Num, z: Num, gap: Num, pit: Num];

export interface FastMessage {
  /** Time of the drive. It goes back with a flashback. */
  t: Num;
  lap: Num;
  lap_ms: Num;
  dist: Num;
  pos: Num;
  sector: Num;
  s1: Num;
  s2: Num;
  /** By the rule of the library, for the lap being driven. */
  counts: boolean | null;
  /** The library's reason, such as "invalidated" or "pit". Not in design 4.3. */
  why_not?: string | null;
  pit: Num;
  gap: Num;
  expect_ms: Num;
  cars: (FastCar | null)[];
}

export interface Wheel {
  c: Num;
  psi: Num;
  wear: Num;
  brake_c: Num;
}

export interface CarMessage {
  /** Front left, front right, rear left, rear right. */
  tyres: Wheel[];
  tyre: Num;
  tyre_age: Num;
  battery: Num;
  mode: Num;
  used: Num;
  gained: Num;
  fuel_laps: Num;
  engine_c: Num;
  limiter: boolean | number | null;
  damage: Record<string, Num> | null;
  /** "drs", "ers", "engine_blown", "engine_seized". Not in design 4.3. */
  faults?: string[] | null;
  wear_parts: Record<string, Num> | null;
  /**
   * The laps the game still gives the fitted tyres. Not in design 4.3: without it, the
   * warning "Tyres past their laps" (5.5, number 10) can't be given.
   */
  tyre_laps?: Num;
}

export interface RaceCar {
  pos: Num;
  lap: Num;
  last_ms: Num;
  best_ms: Num;
  pace_ms: Num;
  tyre: Num;
  age: Num;
  stops: Num;
  penalty_s: Num;
  out: boolean;
}

export interface Rival {
  car: number;
  gap: Num;
  /** The size of the gap now minus a lap ago: below 0 is closer. */
  change: Num;
  line: Num[] | null;
}

export interface TyreSet {
  /** Type, wear and laps left: "16|0|28". */
  key: string;
  type: number;
  wear: Num;
  laps: Num;
  faster_s: Num;
  count: number;
}

export interface RaceMessage {
  cars: (RaceCar | null)[];
  ahead: Rival | null;
  behind: Rival | null;
  /** `from` in words, such as "4 stops in this race". `stops` are those of this race. */
  loss: { s: Num; from: string | null; stops: Num } | null;
  /** As the game says it: 0 none, 1 real, 2 virtual, 3 formation lap. */
  safety_car: Num;
  /** To the next yellow part, 0 inside one. */
  yellow_m: Num;
  yellow_parts: [number, number][] | null;
  weather: Num;
  forecast: { min: number; weather: Num; rain_pct: Num }[] | null;
  /**
   * The game marks its forecast as approximate. Not in design 4.3: without it, the word
   * "maybe" of design 5.5 can't be said.
   */
  forecast_approx?: boolean | null;
  air_c: Num;
  track_c: Num;
  window: [Num, Num] | null;
  game_rejoin: Num;
  sets: TyreSet[] | null;
  /** Cutting warnings in this race. */
  cuts: Num;
  penalty_s: Num;
  reference: { lap_ms: Num; from: string | null; differs: string[] | null } | null;
}

export interface LiveLap {
  lap: number;
  ms: Num;
  s1: Num;
  s2: Num;
  s3: Num;
  counts: boolean | null;
  why_not: string | null;
  tyre: Num;
  /** Laps on the tyres when the lap began. */
  age: Num;
  /** The wheels at the end of the lap. */
  wear: Num[] | null;
  pos: Num;
  stop: boolean | null;
}

export interface LogEntry {
  t: Num;
  kind: string;
  a: Num;
  b: Num;
  value: Num;
}

/** The last message of each kind. A new `uid` sets all the others back to null. */
export interface LiveState {
  state: StateMessage | null;
  drive: DriveMessage | null;
  fast: FastMessage | null;
  car: CarMessage | null;
  race: RaceMessage | null;
  laps: LiveLap[] | null;
  log: LogEntry[] | null;
}

export const NOTHING: LiveState = {
  state: null,
  drive: null,
  fast: null,
  car: null,
  race: null,
  laps: null,
  log: null,
};

export const known = (value: number | null | undefined): value is number =>
  typeof value === "number" && Number.isFinite(value);

const TYRES: Record<number, string> = {
  16: "Soft",
  17: "Medium",
  18: "Hard",
  7: "Inter",
  8: "Wet",
  // Formula 2
  19: "Super soft",
  20: "Soft",
  21: "Medium",
  22: "Hard",
  15: "Wet",
};

/** 16 -> "Soft", null when the game sends a type this page doesn't know. */
export const tyreName = (type: number | null | undefined): string | null =>
  known(type) ? (TYRES[type] ?? null) : null;

export const isRainTyre = (type: number): boolean => type === 7 || type === 8 || type === 15;

/** "SMITH" -> "Smith", null when the name isn't known. */
export function carName(state: LiveState, car: number): string | null {
  const name = state.drive?.cars[car]?.name;
  return name
    ? name.toLowerCase().replace(/(^|[\s'-])\p{L}/gu, (letter) => letter.toUpperCase())
    : null;
}

/** Real or virtual. The formation lap isn't one. Null: not known. */
export function safetyCarOut(state: LiveState): boolean | null {
  const status = state.race?.safety_car;
  return known(status) ? status === 1 || status === 2 : null;
}

export const isRace = (state: LiveState): boolean => state.drive?.kind === "race";

/** The worst of the four wheels, null when one of them isn't known. */
export function worstWheel(wear: readonly (number | null)[] | null | undefined): number | null {
  if (!wear || wear.length < 4 || !wear.every(known)) return null;
  return Math.max(...(wear as number[]));
}

/**
 * A clock that stands still while the game sends nothing, so that a pause doesn't use up
 * "10 s after the pits" or "after 20 s". The time comes in from outside.
 */
export class DriveClock {
  now = 0;
  private last: number | null = null;

  tick(state: LiveState, now_ms: number): number {
    const status = state.state?.state;
    if (this.last !== null && (status === undefined || status === "live")) {
      this.now += Math.max(0, now_ms - this.last);
    }
    this.last = now_ms;
    return this.now;
  }
}

/** Sees a new drive, and a flashback: then what was remembered isn't true any more. */
export class DriveWatch {
  private uid: string | null = null;
  private t: number | null = null;

  changed(state: LiveState): boolean {
    const uid = state.drive?.uid ?? null;
    const t = state.fast?.t ?? null;
    const other = uid !== this.uid || (known(t) && known(this.t) && t < this.t);
    this.uid = uid;
    this.t = known(t) ? t : this.t;
    if (other) this.t = t;
    return other;
  }
}

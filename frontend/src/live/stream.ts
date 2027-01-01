/**
 * The connection to `GET /api/live` and the last state of it (design 4.2, 5.6 and 6).
 *
 * One store for as long as the page is open. It keeps the last message of each kind, follows
 * the warnings, the plan and the stop with every message, and says when the values must not
 * look live. React only hears of it through `subscribe`, so that 20 messages per second
 * don't redraw the page. No JSX here: `npm test` loads this file.
 */
import {
  AC_NOTHING,
  AcWarnings,
  CornerFlash,
  isAcKind,
  normalizeAc,
  type AcKindOfMessage,
  type AcState,
  type AcZone,
} from "./ac.ts";
import { StopWatch, type StopComparison } from "./forecast.ts";
import { PlanBook, type Plan, type PlanStorage } from "./plan.ts";
import {
  known,
  NOTHING,
  type CarMessage,
  type DriveMessage,
  type FastMessage,
  type LiveLap,
  type LiveState,
  type LogEntry,
  type RaceMessage,
  type StateMessage,
} from "./types.ts";
import { Warnings, type Warning } from "./warnings.ts";

export const EVENTS = ["state", "drive", "fast", "car", "race", "laps", "log"] as const;
export type Kind = (typeof EVENTS)[number];

/** What an `EventSource` gives. */
export interface Source {
  onopen: ((event?: unknown) => void) | null;
  onerror: ((event?: unknown) => void) | null;
  addEventListener(type: string, listener: (event: { data: string }) => void): void;
  close(): void;
}

/** "lost": the library doesn't answer. The others are the server's `state`. */
export type Status =
  | "connecting" | "lost" | "no_recorder" | "waiting" | "live" | "silent" | "ended";

export interface StoreOptions {
  source?: (url: string) => Source;
  now?: () => number;
  storage?: () => PlanStorage;
  /** `setTimeout` that gives back its own cancel. */
  later?: (run: () => void, ms: number) => () => void;
}

const URL_OF_EVENTS = "/api/live";
const RETRY_MS = 2000;
const TICK_MS = 500;
/** Longer than the server's own 2 s, so that it speaks first. */
const STALLED_MS = 3000;
/** The gap around the lap: one point every so many metres. */
const CURVE_STEP_M = 8;
/** The engine temperature of the last 4 minutes, a point every 6 s. */
const ENGINE_EVERY_S = 6;
const ENGINE_POINTS = 40;

// --- messages -------------------------------------------------------------------------------

type Raw = Record<string, unknown>;

const isObject = (value: unknown): value is Raw =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const object = (value: unknown): Raw => (isObject(value) ? value : {});
const list = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);

/** The named fields, each null when the message doesn't have it. */
function fields(raw: unknown, names: string): Raw {
  const from = object(raw);
  return Object.fromEntries(names.split(" ").map((name) => [name, from[name] ?? null]));
}

const entry = (names: string) => (raw: unknown) => (isObject(raw) ? fields(raw, names) : null);

/** Pairs of numbers, such as places on the circuit: what isn't one is left out. */
const pairs = (value: unknown): unknown[] | null =>
  Array.isArray(value)
    ? value.filter((p) => Array.isArray(p) && known(p[0] as number) && known(p[1] as number))
    : null;

const car = entry("pos lap last_ms best_ms pace_ms tyre age stops penalty_s out");
const rival = (raw: unknown) => {
  if (!isObject(raw) || typeof raw.car !== "number") return null;
  return { ...fields(raw, "car gap change"), line: Array.isArray(raw.line) ? raw.line : null };
};

const SHAPES: Record<Kind, (raw: unknown) => unknown> = {
  state: (raw) => {
    const message = fields(raw, "state silent_s problem port");
    return { ...message, state: message.state ?? "waiting", reading: object(raw).reading === true };
  },
  drive: (raw) => {
    if (!isObject(raw)) return null;
    return {
      ...fields(raw, "kind track length_m laps_total me"),
      shape: pairs(raw.shape),
      uid: String(raw.uid ?? ""),
      cars: list(raw.cars).map((c) => fields(c, "name number")),
      earlier: entry("engine_c engine_from stop_loss_s stop_from")(raw.earlier),
    };
  },
  fast: (raw) => {
    if (!isObject(raw)) return null;
    return {
      ...fields(raw, "t lap lap_ms dist pos sector s1 s2 counts why_not pit gap expect_ms"),
      cars: list(raw.cars).map((c) => (Array.isArray(c) ? c : null)),
    };
  },
  car: (raw) => {
    if (!isObject(raw)) return null;
    const tyres = list(raw.tyres);
    return {
      ...fields(raw, "tyre tyre_age tyre_laps battery mode used gained fuel_laps engine_c limiter"),
      tyres: [0, 1, 2, 3].map((i) => fields(tyres[i], "c psi wear brake_c")),
      damage: isObject(raw.damage) ? raw.damage : null,
      faults: Array.isArray(raw.faults) ? raw.faults.filter((f) => typeof f === "string") : null,
      wear_parts: isObject(raw.wear_parts) ? raw.wear_parts : null,
    };
  },
  race: (raw) => {
    if (!isObject(raw)) return null;
    const window = list(raw.window);
    return {
      ...fields(raw, "safety_car yellow_m weather forecast_approx air_c track_c game_rejoin cuts penalty_s"),
      cars: list(raw.cars).map((c) => {
        const found = car(c);
        return found && { ...found, out: found.out === true };
      }),
      ahead: rival(raw.ahead),
      behind: rival(raw.behind),
      loss: entry("s from stops")(raw.loss),
      yellow_parts: pairs(raw.yellow_parts),
      forecast: Array.isArray(raw.forecast)
        ? raw.forecast.map((f) => fields(f, "min weather rain_pct")).filter((f) => known(f.min as number))
        : null,
      window: window.length === 2 ? window : null,
      sets: Array.isArray(raw.sets)
        ? raw.sets
            .map((s) => fields(s, "key type wear laps faster_s count"))
            .filter((s) => typeof s.key === "string" && typeof s.type === "number")
        : null,
      reference: isObject(raw.reference)
        ? { ...fields(raw.reference, "lap_ms from"), differs: list(raw.reference.differs).filter((d) => typeof d === "string") }
        : null,
    };
  },
  laps: (raw) =>
    list(raw).filter(isObject).map((lap) => ({
      ...fields(lap, "ms s1 s2 s3 counts why_not tyre age wear pos stop"),
      lap: typeof lap.lap === "number" ? lap.lap : 0,
    })),
  log: (raw) => list(raw).filter(isObject).map((e) => fields(e, "t kind a b value")),
};

interface Messages {
  state: StateMessage;
  drive: DriveMessage;
  fast: FastMessage;
  car: CarMessage;
  race: RaceMessage;
  laps: LiveLap[];
  log: LogEntry[];
}

/** A message in the shape of `types.ts`: what was left out is null or empty, never missing. */
export function normalize<K extends Kind>(kind: K, raw: unknown): Messages[K] | null {
  return SHAPES[kind](raw) as Messages[K] | null;
}

// --- the store ------------------------------------------------------------------------------

export interface CurvePoint {
  dist: number;
  gap: number;
}

const unchanged = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

export class LiveStore {
  data: LiveState = NOTHING;
  /** The drive, when it is one of Assetto Corsa (feature 013); then `data` only has `state`. */
  ac: AcState = AC_NOTHING;
  link: "connecting" | "open" | "lost" = "connecting";
  warnings: Warning[] = [];
  stop: StopComparison | null = null;
  /** The coach's corner, while it shows in the view for driving (R8.4). */
  corner: AcZone | null = null;
  plan: Plan | null = null;
  readonly book: PlanBook;
  /** The fast message before the last one and when both came, to move the cars between. */
  before: FastMessage | null = null;
  before_at = 0;
  fast_at = 0;
  /** The gap to the reference along the lap being driven. */
  curve: CurvePoint[] = [];
  /** The engine temperature of the last minutes, oldest first. */
  engine: { t: number; c: number }[] = [];

  private readonly warner = new Warnings();
  private readonly acWarner = new AcWarnings();
  private readonly flash = new CornerFlash();
  private readonly stopper = new StopWatch();
  private readonly source: (url: string) => Source;
  private readonly now: () => number;
  private readonly later: (run: () => void, ms: number) => () => void;
  private readonly listeners = new Set<() => void>();
  private open: Source | null = null;
  private cancel: (() => void)[] = [];
  private last_at = 0;
  private state_at = 0;
  private curve_of = "";

  constructor(options: StoreOptions = {}) {
    this.source = options.source ?? ((url) => new EventSource(url) as unknown as Source);
    this.now = options.now ?? (() => performance.now());
    this.later =
      options.later ??
      ((run, ms) => {
        const timer = setTimeout(run, ms);
        return () => clearTimeout(timer);
      });
    this.book = new PlanBook(options.storage);
  }

  // --- the connection

  /** Also again after `close`: what was shown then doesn't count as live. */
  start(): void {
    this.link = "connecting";
    this.data = { ...this.data, state: null };
    this.connect();
    const tick = () => {
      this.emit();
      this.cancel[0] = this.later(tick, TICK_MS);
    };
    this.cancel[0] = this.later(tick, TICK_MS);
  }

  close(): void {
    this.open?.close();
    this.open = null;
    for (const cancel of this.cancel) cancel?.();
    this.cancel = [];
  }

  private connect(): void {
    const source = this.source(URL_OF_EVENTS);
    this.open = source;
    source.onopen = () => {
      if (source !== this.open) return;
      this.link = "open";
      this.last_at = this.now();
      this.emit();
    };
    // The browser tries again by itself only for some failures, so it is always done here.
    source.onerror = () => {
      if (source !== this.open) return;
      source.close();
      this.open = null;
      this.link = "lost";
      // The old "live" mustn't be taken for the next connection's.
      this.data = { ...this.data, state: null };
      this.cancel[1] = this.later(() => this.connect(), RETRY_MS);
      this.emit();
    };
    // "coach" is only of Assetto Corsa.
    for (const kind of [...EVENTS, "coach"] as const) {
      source.addEventListener(kind, (event) => {
        if (source !== this.open) return;
        let message: Messages[Kind] | null;
        try {
          const raw: unknown = JSON.parse(event.data);
          // The drive says which game it is; what follows is of that game.
          const assetto =
            kind === "drive"
              ? (raw as { game?: unknown } | null)?.game === "assetto_corsa"
              : this.ac.drive !== null;
          if (assetto && kind !== "state") {
            if (isAcKind(kind)) this.takeAc(kind, raw);
            return;
          }
          if (kind === "coach") return;
          message = normalize(kind, raw);
        } catch {
          return;
        }
        if (message) this.take(kind as Kind, message);
      });
    }
  }

  // --- what the page asks

  status(): Status {
    if (this.link !== "open") return this.link;
    const state = this.data.state?.state;
    if (!state) return "connecting";
    if (this.stalled()) return state === "waiting" ? "lost" : "silent";
    return state;
  }

  /** The server says at least once a second what it does, except when the drive is over. */
  stalled(): boolean {
    const state = this.data.state?.state;
    return (
      this.link === "open" &&
      (state === "live" || state === "silent" || state === "waiting") &&
      this.now() - this.last_at > STALLED_MS
    );
  }

  /** True when the values shown are old ones. */
  stale(): boolean {
    const status = this.status();
    return (
      status === "silent" || status === "ended" || this.data.state?.problem === "error" ||
      this.paused()
    );
  }

  /** Assetto Corsa says it itself; in a pause it still sends once a second. */
  paused(): boolean {
    const status = this.status();
    return (
      (status === "live" || status === "silent") &&
      this.ac.fast?.paused === true &&
      this.now() - this.fast_at <= STALLED_MS
    );
  }

  /** How long no data has come, in whole seconds. */
  silentSeconds(): number {
    const state = this.data.state;
    const told = state?.state === "silent";
    const since = told ? this.state_at : this.last_at;
    return Math.floor((told ? (state.silent_s ?? 0) : 0) + (this.now() - since) / 1000);
  }

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };

  // --- the plan

  choose(change: { lap?: number; set?: string }): void {
    this.book.choose(this.data, change);
    this.readPlan();
    this.follow();
    this.emit();
  }

  /** After another page of this browser changed the plan. */
  refresh(): void {
    this.readPlan();
    this.follow();
    this.emit();
  }

  private readPlan(): void {
    const plan = this.book.current(this.data);
    if (!unchanged(plan, this.plan)) this.plan = plan;
  }

  // --- messages

  private take<K extends Kind>(kind: K, message: Messages[K]): void {
    const now = this.now();
    this.last_at = now;
    if (kind === "drive") this.ac = AC_NOTHING;
    const old = this.data.drive?.uid;
    if (kind === "drive" && (message as DriveMessage).uid !== old) {
      this.data = { ...NOTHING, state: this.data.state, drive: message as DriveMessage };
      this.before = null;
      this.curve = [];
      this.engine = [];
    } else {
      if (kind === "fast") {
        this.before = this.data.fast;
        this.before_at = this.fast_at;
        this.fast_at = now;
      }
      if (kind === "state") this.state_at = now;
      this.data = { ...this.data, [kind]: message };
    }
    if (kind === "fast") this.followCurve();
    if (kind === "car") this.followEngine();
    if (kind === "drive" || kind === "race") this.readPlan();
    this.follow();
    this.emit();
  }

  private takeAc(kind: AcKindOfMessage, raw: unknown): void {
    const message = normalizeAc(kind, raw);
    // The coach can take back what it said.
    if (!message && !(kind === "coach" && raw === null)) return;
    const now = this.now();
    this.last_at = now;
    if (kind === "drive" && (message as AcState["drive"])!.uid !== this.ac.drive?.uid) {
      // Nothing of the drive before stays, of whichever game.
      this.data = { ...NOTHING, state: this.data.state };
      this.ac = { ...AC_NOTHING, drive: message as AcState["drive"] };
      this.before = null;
      this.curve = [];
      this.engine = [];
      this.plan = null;
      this.stop = null;
    } else {
      if (kind === "fast") this.fast_at = now;
      this.ac = { ...this.ac, [kind]: message };
    }
    this.follow();
    this.emit();
  }

  private follow(): void {
    const now = this.now();
    const warnings = this.ac.drive
      ? this.acWarner.update(this.data.state, this.ac, now)
      : this.warner.update(this.data, now, this.plan);
    if (!unchanged(warnings, this.warnings)) this.warnings = warnings;
    const corner = this.flash.update(this.data.state, this.ac, now);
    if (!unchanged(corner, this.corner)) this.corner = corner;
    const stop = this.stopper.update(this.data, now);
    if (!unchanged(stop, this.stop)) this.stop = stop;
  }

  private followCurve(): void {
    const fast = this.data.fast!;
    const of = `${fast.lap} ${this.data.race?.reference?.lap_ms}`;
    const last = this.curve.at(-1);
    if (of !== this.curve_of || (last && known(fast.dist) && fast.dist < last.dist - 100)) {
      this.curve = [];
      this.curve_of = of;
    }
    if ((fast.pit ?? 0) > 0) this.curve = [];
    else if (known(fast.dist) && fast.dist >= 0 && known(fast.gap)) {
      const end = this.curve.at(-1);
      if (!end || fast.dist - end.dist >= CURVE_STEP_M) {
        this.curve.push({ dist: fast.dist, gap: fast.gap });
      }
    }
  }

  private followEngine(): void {
    const t = this.data.fast?.t;
    const c = this.data.car?.engine_c;
    if (!known(t) || !known(c)) return;
    // After a flashback, what is newer never happened.
    while (this.engine.length && this.engine.at(-1)!.t > t) this.engine.pop();
    const last = this.engine.at(-1);
    if (!last || t - last.t >= ENGINE_EVERY_S) {
      this.engine = [...this.engine, { t, c }].slice(-ENGINE_POINTS);
    }
  }

  private emit(): void {
    for (const listener of this.listeners) listener();
  }
}

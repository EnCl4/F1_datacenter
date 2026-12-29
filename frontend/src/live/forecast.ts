/**
 * What follows from a stop on a chosen lap (design 5.3 and 5.4).
 *
 * Fixed formulas over the last messages. What can't be known comes out as null: a wrong
 * place is worse than none. No JSX here: `npm test` loads this file.
 */
import {
  DriveClock,
  DriveWatch,
  isRace,
  isRainTyre,
  known,
  safetyCarOut,
  tyreName,
  worstWheel,
  type LiveLap,
  type LiveState,
  type RaceCar,
  type TyreSet,
} from "./types.ts";

/** Closer than this to another car is traffic. */
export const TRAFFIC_S = 1.5;
/** A difference in pace counts up to this much per lap. */
const PACE_LIMIT_S = 1.5;
/** From this many laps on a set, its own wear gives the wear per lap. */
const OWN_WEAR_FROM_LAPS = 1.5;
/** Measured in a real race: the age of the tyres is right after 20 to 100 m of a lap. */
const AGE_LATE_M = 200;
const POSITION_AFTER_MS = 10_000;
/** Of the ring as it is drawn. */
export const RING_RADIUS_PX = 112;
const CAR_PX = 18;
const MARKER_PX = 21;

const clamp = (value: number, low: number, high: number) =>
  Math.max(low, Math.min(high, value));

export interface Neighbour {
  car: number;
  /** Always positive. */
  gap_s: number;
  /** 0 on the driver's lap, 1 a lap ahead, -1 a lap behind. */
  laps: number;
}

export interface GapThen {
  car: number;
  /** After the stop; ahead is positive. A car a lap behind is about minus one lap time. */
  gap_s: number;
  /** The same on the road, within half a lap. Null without the driver's pace. */
  road_s: number | null;
}

export interface Rejoin {
  lap: number;
  pos: number | null;
  /** "game": no time lost is known, so `pos` is the game's own and nothing else is there. */
  from: "forecast" | "game";
  loss_s: number | null;
  /** The next cars on the road, lapped ones included. */
  ahead: Neighbour | null;
  behind: Neighbour | null;
  /** To the nearest car on the road. */
  clear_s: number | null;
  traffic: boolean | null;
  /** The cars whose gap is known, from the front to the back. */
  gaps: GapThen[];
}

/** Where the driver is in the race, in laps: 15.25 is a quarter into lap 16. */
function lapsDriven(state: LiveState): number | null {
  const lap = state.fast?.lap;
  const dist = state.fast?.dist;
  const length = state.drive?.length_m;
  if (!known(lap) || !known(dist) || !known(length) || length <= 0) return null;
  // Before the start line of the first lap the distance is negative.
  return lap - 1 + clamp(dist / length, 0, 1);
}

/** From now to the end of `lap`, never below 0. */
export function lapsToGo(state: LiveState, lap: number): number | null {
  const driven = lapsDriven(state);
  return driven === null ? null : Math.max(0, lap - driven);
}

const pace = (car: RaceCar | null | undefined): number | null =>
  known(car?.pace_ms) && car.pace_ms > 0 ? car.pace_ms / 1000 : null;

/** One lap at the driver's pace, in s: once around the ring. */
export function ringLap(state: LiveState): number | null {
  const me = state.drive?.me;
  return known(me) ? pace(state.race?.cars[me]) : null;
}

/** A gap on the road: the nearest way around, within half a lap. */
function onRoad(gap: number, lap_s: number): number {
  const rest = gap - Math.round(gap / lap_s) * lap_s;
  return rest <= -lap_s / 2 ? rest + lap_s : rest;
}

interface Field {
  gaps: { car: number; gap_s: number }[];
  /** Cars laps ahead whose gap isn't known; they are ahead anyway. */
  far_ahead: number;
  /** A car is somewhere on the road, but not where. */
  hidden: boolean;
  /** A car could be on either side of the driver. */
  open: boolean;
}

/** Every other car's gap at the end of `lap`, without a stop. */
function gapsAt(state: LiveState, lap: number | null): Field | null {
  const me = state.drive?.me;
  const cars = state.race?.cars;
  const fast = state.fast?.cars;
  if (!known(me) || !cars || !fast || !cars[me]) return null;
  const n = lap === null ? 0 : lapsToGo(state, lap);
  if (n === null) return null;
  const mine = cars[me];
  const field: Field = { gaps: [], far_ahead: 0, hidden: false, open: false };
  cars.forEach((car, i) => {
    if (!car || i === me || car.out) return;
    const gap = fast[i]?.[2];
    const [own, other] = [pace(mine), pace(car)];
    if (known(gap) && (n === 0 || (own !== null && other !== null))) {
      const change = n === 0 ? 0 : clamp(own! - other!, -PACE_LIMIT_S, PACE_LIMIT_S) * n;
      field.gaps.push({ car: i, gap_s: gap + change });
      return;
    }
    field.hidden = true;
    // Two laps apart, no stop changes who is ahead.
    const apart = known(car.lap) && known(mine.lap) ? car.lap - mine.lap : 0;
    if (apart >= 2) field.far_ahead += 1;
    else if (apart > -2) field.open = true;
  });
  return field;
}

export interface Loss {
  s: number;
  /** Where it comes from, as the message says it. */
  from: string | null;
  /** Measured in this race; fewer than 3 when the time is from earlier. */
  stops: number | null;
}

/** The time a stop costs: this race, else earlier ones (D12). Null: not known. */
export function stopLoss(state: LiveState): Loss | null {
  if (!isRace(state) || safetyCarOut(state) !== false) return null;
  const now = state.race?.loss;
  if (known(now?.s)) return { s: now.s, from: now.from, stops: now.stops };
  const earlier = state.drive?.earlier;
  if (!known(earlier?.stop_loss_s)) return null;
  return { s: earlier.stop_loss_s, from: earlier.stop_from, stops: null };
}

const passed = (state: LiveState, lap: number) => known(state.fast?.lap) && lap < state.fast.lap;

/**
 * The place after a stop at the end of `lap`. Null when it isn't known: behind a safety
 * car, outside a race, before the messages are there, or for a lap that is over.
 */
export function rejoin(state: LiveState, lap: number): Rejoin | null {
  if (!isRace(state) || safetyCarOut(state) !== false || !state.race) return null;
  if (passed(state, lap)) return null;
  const loss = stopLoss(state)?.s;
  if (!known(loss)) {
    const game = state.race.game_rejoin;
    if (!known(game) || game <= 0) return null;
    return {
      lap, pos: game, from: "game", loss_s: null,
      ahead: null, behind: null, clear_s: null, traffic: null, gaps: [],
    };
  }
  const field = gapsAt(state, lap);
  if (!field) return null;
  const lap_s = ringLap(state);
  const gaps = field.gaps
    .map(({ car, gap_s }) => {
      const then = gap_s + loss;
      return { car, gap_s: then, road_s: lap_s === null ? null : onRoad(then, lap_s) };
    })
    .sort((a, b) => b.gap_s - a.gap_s);
  const pos = field.open
    ? null
    : 1 + field.far_ahead + gaps.filter((g) => g.gap_s > 0).length;

  let ahead: Neighbour | null = null;
  let behind: Neighbour | null = null;
  // With a car somewhere unknown, the next one on the road could be that car.
  if (lap_s !== null && !field.hidden) {
    for (const g of gaps) {
      const road = g.road_s!;
      const next = { car: g.car, gap_s: Math.abs(road), laps: Math.round((g.gap_s - road) / lap_s) };
      if (road > 0) {
        if (!ahead || next.gap_s < ahead.gap_s) ahead = next;
      } else if (!behind || next.gap_s < behind.gap_s) behind = next;
    }
  }
  const nearest = Math.min(ahead?.gap_s ?? Infinity, behind?.gap_s ?? Infinity);
  const clear_s = Number.isFinite(nearest) ? nearest : null;
  return {
    lap, pos, from: "forecast", loss_s: loss, ahead, behind, clear_s,
    traffic: clear_s === null ? null : clear_s < TRAFFIC_S, gaps,
  };
}

export interface LapBox {
  lap: number;
  forecast: Rejoin | null;
}

/** The nine boxes: around the planned lap, or the laps from four on without a plan. */
export function aroundLaps(state: LiveState, lap: number | null): LapBox[] {
  const now = state.fast?.lap;
  const total = state.drive?.laps_total;
  if (!isRace(state) || !known(now) || !known(total)) return [];
  const last = Math.max(now, total - 8);
  const first = clamp(lap === null ? now + 4 : lap - 3, now, last);
  const boxes: LapBox[] = [];
  for (let l = first; l < first + 9 && l <= total; l += 1) {
    boxes.push({ lap: l, forecast: rejoin(state, l) });
  }
  return boxes;
}

// --- tyres ----------------------------------------------------------------------------

export interface WearThen {
  /** Worst wheel at the end of the lap, 100 at most. */
  wear: number;
  per_lap: number;
}

/** The worst wheel's wear per lap on the fitted tyres. */
export function wearPerLap(state: LiveState): number | null {
  const { car, fast, drive } = state;
  const worst = worstWheel(car?.tyres.map((w) => w.wear));
  const length = drive?.length_m;
  if (!car || !known(car.tyre_age) || !known(fast?.dist) || !known(length) || length <= 0) {
    return null;
  }
  // The game counts the finished lap up to 1 s after the line, and its wear before that.
  const before = state.laps?.find((lap) => lap.lap === (fast.lap ?? 0) - 1);
  const late =
    fast.dist < AGE_LATE_M && before?.tyre === car.tyre && before.age === car.tyre_age;
  const laps = car.tyre_age + (late ? 1 : 0) + clamp(fast.dist / length, 0, 1);
  if (laps >= OWN_WEAR_FROM_LAPS) return worst === null ? null : worst / laps;
  if (!known(fast.lap) || !known(car.tyre)) return null;
  // The end of the last set of the same type, before the fitted one.
  const fitted = fast.lap - car.tyre_age;
  const stops = new Set((state.laps ?? []).filter((l) => l.stop).map((l) => l.lap));
  for (const lap of [...(state.laps ?? [])].sort((a, b) => b.lap - a.lap)) {
    if (lap.lap >= fitted || lap.tyre !== car.tyre) continue;
    // A lap out has the wear of the new tyres, but type and age of the old ones.
    if (stops.has(lap.lap - 1)) continue;
    const then = worstWheel(lap.wear);
    // `age` is from the start of the lap, the wear from its end.
    if (then === null || !known(lap.age) || lap.age + 1 < OWN_WEAR_FROM_LAPS) continue;
    return then / (lap.age + 1);
  }
  return null;
}

/** The wear of the fitted tyres at the end of `lap` (R4.6). Null for a lap that is over. */
export function wearOn(state: LiveState, lap: number): WearThen | null {
  if (passed(state, lap)) return null;
  const worst = worstWheel(state.car?.tyres.map((w) => w.wear));
  const per_lap = wearPerLap(state);
  const n = lapsToGo(state, lap);
  if (worst === null || per_lap === null || n === null) return null;
  return { wear: Math.min(100, worst + per_lap * n), per_lap };
}

export interface Lasts {
  /** The last lap the game gives the set. */
  until: number;
  /** Laps to spare at the end; below 0 is short. Null when the race's length isn't known. */
  spare: number | null;
}

/** How long a set fitted at the end of `lap` lasts (R4.3). */
export function lastsUntil(
  set: TyreSet | null,
  lap: number,
  total: number | null,
): Lasts | null {
  if (!set || !known(set.laps)) return null;
  const until = lap + set.laps;
  return { until, spare: known(total) ? until - total : null };
}

/**
 * True when the chosen set breaks the rule of two dry types (R4.8), null when the tyres
 * used so far aren't all known.
 */
export function tyreRule(state: LiveState, set: TyreSet | null): boolean | null {
  if (!isRace(state) || !set) return null;
  const now = state.fast?.lap;
  const used = new Map((state.laps ?? []).map((lap) => [lap.lap, lap.tyre]));
  const types = [...used.values(), state.car?.tyre, set.type].filter(known);
  if (types.some(isRainTyre) || new Set(types).size > 1) return false;
  const me = state.drive?.me;
  if (!known(now) || !known(me) || !known(state.car?.tyre)) return null;
  // With every stop seen, a lap that isn't known had the tyres of its neighbours.
  const stops = (state.laps ?? []).filter((lap) => lap.stop).length;
  if (stops === state.race?.cars[me]?.stops) return true;
  for (let lap = 1; lap < now; lap += 1) if (!known(used.get(lap))) return null;
  return true;
}

/** "Soft again: in a dry race you still need a Medium or a Hard." */
export function tyreRuleText(set: TyreSet): string {
  const name = tyreName(set.type);
  if (!name) return "In a dry race you still need another type of tyre.";
  const f2 = set.type >= 19;
  const others = (f2 ? [19, 20, 21, 22] : [16, 17, 18]).filter((type) => type !== set.type);
  // In Formula 2 only two of the four are there, and the message doesn't say which.
  const need = f2 ? "another type" : others.map((type) => `a ${tyreName(type)}`).join(" or ");
  return `${name} again: in a dry race you still need ${need}.`;
}

// --- the ring -------------------------------------------------------------------------

export interface RingCar {
  car: number;
  /** Where it is drawn: before the stop, ahead is positive. */
  gap_s: number;
  /** Clockwise from the top, 0 to 2π. */
  angle: number;
  /** 0 on the ring, 1 outside, 2 inside. */
  lane: 0 | 1 | 2;
  pos: number | null;
  /** Directly ahead of or behind the landing place. */
  next: boolean;
}

export interface Ring {
  /** Once around, in s. */
  lap_s: number;
  cars: RingCar[];
  /** The driver now, always at the top. */
  me: { angle: 0; pos: number | null };
  /** Null when the place isn't known: safety car, in the pits, or no time lost. */
  landing: { angle: number; forecast: Rejoin } | null;
}

const TURN = 2 * Math.PI;
const turned = (angle: number) => ((angle % TURN) + TURN) % TURN;

/** The ring for a stop at the end of `lap`, or on the lap being driven when null (R4.15). */
export function ring(
  state: LiveState,
  lap: number | null,
  radius_px = RING_RADIUS_PX,
): Ring | null {
  const lap_s = ringLap(state);
  const now = state.fast?.lap;
  if (!isRace(state) || lap_s === null || !known(now)) return null;
  const stop = Math.max(lap ?? now, now);
  const forecast = state.fast?.pit === 0 ? rejoin(state, stop) : null;
  const lands = forecast?.from === "forecast" ? forecast : null;
  // The cars as they will be at the stop, so that the landing place is right among them.
  const field = gapsAt(state, lands ? stop : null);
  if (!field) return null;
  const angleOf = (gap: number) => turned((gap / lap_s) * TURN);
  const landing = lands ? { angle: angleOf(-lands.loss_s!), forecast: lands } : null;
  const px = (a: number, b: number) => {
    const between = turned(a - b);
    return Math.min(between, TURN - between) * radius_px;
  };
  const lanes: number[][] = [[], [], []];
  const cars = field.gaps
    .map(({ car, gap_s }) => ({ car, gap_s, angle: angleOf(gap_s) }))
    .sort((a, b) => a.angle - b.angle)
    .map((c): RingCar => {
      const marked =
        px(c.angle, 0) < MARKER_PX || (landing !== null && px(c.angle, landing.angle) < MARKER_PX);
      // The free space in each lane. The marks of the driver sit on the middle one.
      const space = lanes.map((there) => Math.min(...there.map((a) => px(a, c.angle)), Infinity));
      const open = ([0, 1, 2] as const).filter((lane) => lane > 0 || !marked);
      const lane =
        open.find((l) => space[l] >= CAR_PX) ?? open.reduce((a, b) => (space[b] > space[a] ? b : a));
      lanes[lane].push(c.angle);
      return {
        ...c,
        lane,
        pos: state.race?.cars[c.car]?.pos ?? null,
        next: lands !== null && (c.car === lands.ahead?.car || c.car === lands.behind?.car),
      };
    });
  return { lap_s, cars, me: { angle: 0, pos: state.fast?.pos ?? null }, landing };
}

// --- penalties ------------------------------------------------------------------------

/** The driver's place with every car's penalty seconds added (5.4). Null when not known. */
export function withPenalties(state: LiveState): number | null {
  const me = state.drive?.me;
  const cars = state.race?.cars;
  const fast = state.fast?.cars;
  if (!isRace(state) || !known(me) || !cars || !fast) return null;
  const mine = cars[me];
  if (!mine || !known(mine.pos) || !known(mine.penalty_s)) return null;
  let pos = 1;
  for (const [i, car] of cars.entries()) {
    if (!car || i === me || car.out) continue;
    if (!known(car.pos) || !known(car.penalty_s)) return null;
    let ahead = car.pos < mine.pos;
    // Only a different penalty can change the order; the rest is as the game says it.
    if (car.penalty_s !== mine.penalty_s) {
      const gap = fast[i]?.[2];
      if (known(gap)) ahead = gap - car.penalty_s + mine.penalty_s > 0;
      else if (!known(car.lap) || !known(mine.lap) || Math.abs(car.lap - mine.lap) < 2) return null;
    }
    if (ahead) pos += 1;
  }
  return pos;
}

// --- the stop itself ------------------------------------------------------------------

/** A lap that counts, without a stop or a safety car (glossary). */
const isNormal = (lap: LiveLap) => lap.counts === true && lap.stop !== true && known(lap.ms);

/**
 * Lap in and lap out against the middle of the 3 normal laps before (5.3), in s. Null until
 * the lap out is finished, and when one of these laps isn't there or had a safety car.
 * The message gives only one reason per lap, and for these two it is the stop: laps behind
 * a safety car come in as `behind_safety_car`.
 */
export function stopCost(
  laps: readonly LiveLap[] | null,
  lap_in: number,
  behind_safety_car: ReadonlySet<number> = new Set(),
): number | null {
  if (!laps) return null;
  const at = (n: number) => laps.find((lap) => lap.lap === n);
  const [into, out] = [at(lap_in), at(lap_in + 1)];
  if (!known(into?.ms) || !known(out?.ms)) return null;
  const slow = (lap: LiveLap) => lap.why_not === "safety_car" || behind_safety_car.has(lap.lap);
  if (slow(into) || slow(out)) return null;
  const before = laps
    .filter((lap) => lap.lap < lap_in && isNormal(lap))
    .sort((a, b) => b.lap - a.lap)
    .slice(0, 3)
    .map((lap) => lap.ms!)
    .sort((a, b) => a - b);
  return before.length < 3 ? null : (into.ms + out.ms - 2 * before[1]) / 1000;
}

export interface StopComparison {
  /** "pits": the plan stands still. "out": the place isn't settled yet. "done": it is. */
  phase: "pits" | "out" | "done";
  /** The lap on which the driver came in. */
  lap: number;
  /** From the moment of entering. Null when it wasn't known then, or not seen. */
  forecast: Rejoin | null;
  /** 10 s after leaving the pits. */
  pos: number | null;
  /** Known at the end of the lap out. */
  cost_s: number | null;
}

/**
 * Follows the driver through the pits (R4.12). One for as long as the page is open; `update`
 * with every message. It answers null until the first stop that it has seen.
 */
export class StopWatch {
  private readonly clock = new DriveClock();
  private readonly watch = new DriveWatch();
  private stop: (StopComparison & { stops: number | null; out_at: number | null }) | null = null;
  private seen = false;
  private safety = new Set<number>();

  update(state: LiveState, now_ms: number): StopComparison | null {
    const now = this.clock.tick(state, now_ms);
    if (this.watch.changed(state)) {
      this.stop = null;
      this.seen = false;
      this.safety = new Set();
    }
    const pit = state.fast?.pit;
    const lap = state.fast?.lap;
    if (!isRace(state) || !known(pit) || !known(lap)) return this.answer();
    if (safetyCarOut(state)) this.safety.add(lap);
    const me = state.drive?.me;
    const stops = (known(me) ? state.race?.cars[me]?.stops : null) ?? null;

    if (pit > 0) {
      if (this.stop?.phase !== "pits") {
        this.stop = {
          phase: "pits",
          lap,
          // Opened while in the pits: the moment of entering is gone.
          forecast: this.seen ? rejoin(state, lap) : null,
          pos: null,
          cost_s: null,
          stops,
          out_at: null,
        };
      }
    } else if (this.stop) {
      const stop = this.stop;
      if (stop.phase === "pits") {
        stop.phase = "out";
        stop.out_at = now;
      }
      if (stop.phase === "out" && now - stop.out_at! >= POSITION_AFTER_MS) {
        // Through the pits without new tyres: nothing to compare.
        if (known(stops) && known(stop.stops) && stops <= stop.stops) this.stop = null;
        else {
          stop.phase = "done";
          stop.pos = state.fast?.pos ?? null;
        }
      }
      if (this.stop) stop.cost_s = stopCost(state.laps, stop.lap, this.safety);
    }
    this.seen = true;
    return this.answer();
  }

  private answer(): StopComparison | null {
    if (!this.stop) return null;
    const { phase, lap, forecast, pos, cost_s } = this.stop;
    return { phase, lap, forecast, pos, cost_s };
  }
}

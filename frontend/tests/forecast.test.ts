import assert from "node:assert/strict";
import test from "node:test";
import * as f from "../src/live/forecast.ts";
import {
  NOTHING,
  type FastCar,
  type LiveLap,
  type LiveState,
  type RaceCar,
  type TyreSet,
} from "../src/live/types.ts";

const near = (value: number | null | undefined, wanted: number) =>
  assert.ok(Math.abs((value ?? NaN) - wanted) < 1e-6, `${value} instead of ${wanted}`);

type Other = Partial<RaceCar> & { gap: number | null };

const raceCar = (more: Partial<RaceCar> = {}): RaceCar => ({
  pos: 1, lap: 10, last_ms: 90000, best_ms: 89000, pace_ms: 90000, tyre: 16, age: 9, stops: 0,
  penalty_s: 0, out: false, ...more,
});

/**
 * Halfway round lap 10 of 20, on a circuit of 5000 m, at a pace of 90 s. The driver is car 0
 * and a stop costs 20 s. The other cars come in from the front to the back.
 */
function race(others: Other[] = [], more: Partial<LiveState> = {}): LiveState {
  const pos = 1 + others.filter((o) => (o.gap ?? 0) > 0).length;
  const cars = others.map((o, i) => {
    const { gap, ...rest } = o;
    return raceCar({ pos: i + 1 < pos ? i + 1 : i + 2, ...rest });
  });
  return {
    ...NOTHING,
    state: { state: "live", silent_s: 0, reading: false },
    drive: {
      uid: "1", kind: "race", track: "North Ring", length_m: 5000, laps_total: 20, me: 0,
      cars: [{ name: "ME", number: 1 }, ...others.map((_, i) => ({ name: `CAR ${i}`, number: i }))],
      shape: null, earlier: null,
    },
    fast: {
      t: 900, lap: 10, lap_ms: 45000, dist: 2500, pos, sector: 1, s1: null, s2: null, counts: true,
      pit: 0, gap: null, expect_ms: null,
      cars: [[0, 0, 0, 0], ...others.map((o): FastCar => [0, 0, o.gap, 0])],
    },
    race: {
      cars: [raceCar({ pos }), ...cars],
      ahead: null, behind: null, loss: { s: 20, from: "race", stops: 4 }, safety_car: 0,
      yellow_m: null, yellow_parts: null, weather: 0, forecast: [], air_c: 20, track_c: 30,
      window: null, game_rejoin: 7, sets: [], cuts: 0, penalty_s: 0, reference: null,
    },
    car: {
      tyres: [30, 38, 20, 25].map((wear) => ({ c: 90, psi: 22, wear, brake_c: 400 })),
      tyre: 16, tyre_age: 9, battery: 50, mode: 1, used: 0, gained: 0, fuel_laps: 1, engine_c: 120,
      limiter: false, damage: {}, wear_parts: {},
    },
    laps: Array.from({ length: 9 }, (_, i) => lap(i + 1)),
    ...more,
  };
}

const lap = (n: number, more: Partial<LiveLap> = {}): LiveLap => ({
  lap: n, ms: 90000, s1: 30000, s2: 30000, s3: 30000, counts: true, why_not: null, tyre: 16,
  age: n - 1, wear: [n, n, n, n], pos: 1, stop: false, ...more,
});

const set = (type: number, laps: number | null = 28): TyreSet => ({
  key: `${type}|0|${laps}`, type, wear: 0, laps, faster_s: 0, count: 1,
});

const change = <K extends keyof LiveState>(state: LiveState, kind: K, more: object): LiveState => ({
  ...state,
  [kind]: { ...(state[kind] as object), ...more },
});

// --- the place after a stop -------------------------------------------------------------

test("the laps to go are a fraction, and never below 0", () => {
  assert.equal(f.lapsToGo(race(), 10), 0.5);
  assert.equal(f.lapsToGo(race(), 12), 2.5);
  assert.equal(f.lapsToGo(race(), 9), 0);
  // Before the start line of lap 1.
  assert.equal(f.lapsToGo(change(race(), "fast", { lap: 1, dist: -200 }), 1), 1);
  assert.equal(f.lapsToGo(change(race(), "fast", { dist: null }), 10), null);
});

test("gap, pace and time lost give the place, worked out by hand", () => {
  // Lap 12: 2.5 laps to go.
  const state = race([
    { gap: 3, pace_ms: 89000 }, // 3 + 1 × 2.5 + 20 = 25.5
    { gap: -15, pace_ms: 90000 }, // 5
    { gap: -21, pace_ms: 89200 }, // -21 + 0.8 × 2.5 + 20 = 1
    { gap: -22, pace_ms: 90400 }, // -22 - 1 + 20 = -3
    { gap: -40, pace_ms: 90000 }, // -20
  ]);
  const there = f.rejoin(state, 12)!;
  assert.deepEqual(there.gaps.map((g) => g.car), [1, 2, 3, 4, 5]);
  [25.5, 5, 1, -3, -20].forEach((gap, i) => near(there.gaps[i].gap_s, gap));
  assert.equal(there.pos, 4);
  assert.equal(there.from, "forecast");
  assert.equal(there.loss_s, 20);
  assert.equal(there.ahead?.car, 3);
  near(there.ahead?.gap_s, 1);
  assert.equal(there.behind?.car, 4);
  near(there.behind?.gap_s, 3);
  near(there.clear_s, 1);
  assert.equal(there.traffic, true);
});

test("a difference in pace counts up to 1.5 s a lap, both ways", () => {
  const there = f.rejoin(race([{ gap: 0.5, pace_ms: 80000 }, { gap: -30, pace_ms: 99000 }]), 12)!;
  near(there.gaps[0].gap_s, 0.5 + 1.5 * 2.5 + 20);
  near(there.gaps[1].gap_s, -30 - 1.5 * 2.5 + 20);
});

test("traffic is below 1.5 s, and a gap of 0 is not ahead", () => {
  assert.equal(f.rejoin(race([{ gap: -18.5 }]), 10)!.traffic, false);
  assert.equal(f.rejoin(race([{ gap: -18.51 }]), 10)!.traffic, true);
  assert.equal(f.rejoin(race([{ gap: -20 }]), 10)!.pos, 1);
  const alone = f.rejoin(race(), 10)!;
  assert.deepEqual([alone.pos, alone.clear_s, alone.traffic], [1, null, null]);
});

test("a lapped car is traffic, but doesn't take a place", () => {
  // -109 + 20 = -89 s, and once around is 90 s: 1 s ahead on the road, a lap down.
  // 50 + 20 = 70 s ahead is 20 s behind on the road.
  const back = f.rejoin(race([{ gap: -109, lap: 9 }, { gap: 50 }]), 10)!;
  assert.equal(back.pos, 2);
  assert.deepEqual(back.ahead, { car: 1, gap_s: 1, laps: -1 });
  assert.deepEqual(back.behind, { car: 2, gap_s: 20, laps: 1 });
  assert.equal(back.traffic, true);
});

test("a car without a gap: far away it is known, near it isn't", () => {
  const at = (more: Other) => f.rejoin(race([{ gap: 5 }, more]), 10)!;
  assert.equal(at({ gap: null, lap: 7 }).pos, 2);
  assert.equal(at({ gap: null, lap: 12 }).pos, 3);
  assert.equal(at({ gap: null, lap: 10 }).pos, null);
  assert.equal(at({ gap: null, lap: null }).pos, null);
  // It could be the next car on the road.
  assert.deepEqual([at({ gap: null, lap: 7 }).ahead, at({ gap: null, lap: 7 }).clear_s], [null, null]);
  // A car that is out isn't there.
  assert.equal(at({ gap: null, out: true }).pos, 2);
  assert.notEqual(at({ gap: null, out: true }).clear_s, null);
  // Without a pace, the gap at the stop isn't known.
  assert.equal(at({ gap: -3, pace_ms: null }).pos, null);
});

test("no place behind a safety car, in a trial, for a lap that is over, or without messages", () => {
  const state = race([{ gap: 5 }]);
  assert.equal(f.rejoin(change(state, "race", { safety_car: 1 }), 10), null);
  assert.equal(f.rejoin(change(state, "race", { safety_car: 2 }), 10), null);
  assert.equal(f.rejoin(change(state, "race", { safety_car: null }), 10), null);
  assert.equal(f.rejoin(change(state, "drive", { kind: "trial" }), 10), null);
  assert.equal(f.rejoin(state, 9), null);
  assert.equal(f.rejoin(NOTHING, 10), null);
  assert.equal(f.stopLoss(change(state, "race", { safety_car: 1 })), null);
});

test("without a time lost, the place is the game's own", () => {
  const state = change(race([{ gap: 5 }]), "race", { loss: { s: null, from: null, stops: 1 } });
  const there = f.rejoin(state, 10)!;
  assert.deepEqual([there.pos, there.from, there.loss_s, there.ahead], [7, "game", null, null]);
  assert.equal(f.rejoin(change(state, "race", { game_rejoin: 0 }), 10), null);
  assert.equal(f.ring(state, 10)!.landing, null);
  // An earlier race at the circuit is better than the game.
  const earlier = { engine_c: null, engine_from: null, stop_loss_s: 22, stop_from: "2 Dec" };
  const own = change(state, "drive", { earlier });
  assert.deepEqual(f.stopLoss(own), { s: 22, from: "2 Dec", stops: null });
  assert.equal(f.rejoin(own, 10)!.from, "forecast");
});

test("nine boxes around the planned lap, inside the race", () => {
  const laps = (state: LiveState, plan: number | null) => f.aroundLaps(state, plan).map((b) => b.lap);
  const at = (now: number) => change(race([{ gap: 5 }]), "fast", { lap: now });
  assert.deepEqual(laps(at(2), 10), [7, 8, 9, 10, 11, 12, 13, 14, 15]);
  assert.deepEqual(laps(at(10), 11), [10, 11, 12, 13, 14, 15, 16, 17, 18]);
  assert.deepEqual(laps(at(10), 20), [12, 13, 14, 15, 16, 17, 18, 19, 20]);
  assert.deepEqual(laps(at(18), 19), [18, 19, 20]);
  assert.deepEqual(laps(at(2), null), [6, 7, 8, 9, 10, 11, 12, 13, 14]);
  assert.deepEqual(laps(at(20), null), [20]);
  assert.deepEqual(laps(change(at(2), "drive", { laps_total: null }), 10), []);
  assert.equal(f.aroundLaps(at(10), 11)[1].forecast?.lap, 11);
});

// --- tyres ------------------------------------------------------------------------------

test("the wear on a lap: worst wheel and its rate", () => {
  // 38 % after 9.5 laps is 4 a lap; 2.5 laps to go.
  const there = f.wearOn(race(), 12)!;
  near(there.per_lap, 4);
  near(there.wear, 48);
  assert.equal(f.wearOn(change(race(), "car", { tyre_age: 1 }), 20)!.wear, 100);
  const missing = race();
  missing.car!.tyres[2].wear = null;
  assert.equal(f.wearOn(missing, 12), null);
  assert.equal(f.wearOn(race(), 9), null);
});

test("before 1.5 laps the rate is the one of the last set of the same type", () => {
  const laps = [
    lap(1, { wear: [3, 2, 1, 1] }), lap(2, { wear: [6, 5, 4, 4] }),
    lap(3, { tyre: 17, age: 0, wear: [1, 1, 1, 1] }), lap(4, { tyre: 17, age: 1, wear: [3, 2, 2, 2] }),
  ];
  const state = (tyre: number, dist: number) => {
    const s = change(race([], { laps }), "car", { tyre, tyre_age: 1 });
    return change(s, "fast", { lap: 6, dist });
  };
  near(f.wearPerLap(state(16, 2499)), 3); // 6 % after 2 laps
  near(f.wearPerLap(state(17, 2499)), 1.5);
  assert.equal(f.wearPerLap(state(18, 2499)), null);
  // From 1.5 laps on, its own.
  near(f.wearPerLap(state(18, 2500)), 38 / 1.5);
});

test("the lap out isn't used for the rate: its wear is of the new tyres", () => {
  const laps = [
    lap(1), lap(2, { wear: [6, 6, 6, 6], stop: true }), lap(3, { age: 2, wear: [1, 1, 1, 1] }),
    lap(4, { tyre: 17, age: 1, stop: true }), lap(5, { tyre: 17, age: 2 }),
  ];
  const state = change(race([], { laps }), "car", { tyre: 16, tyre_age: 0 });
  near(f.wearPerLap(change(state, "fast", { lap: 5, dist: 4000 })), 3);
});

test("just after the line, where the age of the tyres is still that of the lap before", () => {
  // Lap 10 has begun and 9 laps are done, but the game still says 8.
  const at = (dist: number, tyre_age: number) =>
    f.wearPerLap(change(change(race(), "car", { tyre_age }), "fast", { dist }));
  near(at(50, 8), 38 / 9.01);
  near(at(50, 9), 38 / 9.01);
  // Later in the lap it is what it says: another set.
  near(at(2500, 8), 38 / 8.5);
});

test("how long a new set lasts", () => {
  assert.deepEqual(f.lastsUntil(set(16, 5), 12, 20), { until: 17, spare: -3 });
  assert.deepEqual(f.lastsUntil(set(16, 8), 12, 20), { until: 20, spare: 0 });
  assert.deepEqual(f.lastsUntil(set(16, 8), 12, null), { until: 20, spare: null });
  assert.equal(f.lastsUntil(set(16, null), 12, 20), null);
  assert.equal(f.lastsUntil(null, 12, 20), null);
});

test("two dry types in a dry race", () => {
  assert.equal(f.tyreRule(race(), set(16)), true);
  assert.equal(f.tyreRule(race(), set(17)), false);
  assert.equal(f.tyreRule(race(), set(7)), false);
  const wet = race([], { laps: race().laps!.map((l) => (l.lap < 4 ? { ...l, tyre: 7 } : l)) });
  assert.equal(f.tyreRule(wet, set(16)), false);
  const both = race([], { laps: race().laps!.map((l) => (l.lap < 4 ? { ...l, tyre: 17 } : l)) });
  assert.equal(f.tyreRule(both, set(16)), false);
  // A lap that isn't there: without a stop it had the same tyres.
  const stopped = (laps: LiveLap[], stops: number) => {
    const state = race([], { laps });
    state.race!.cars[0]!.stops = stops;
    return f.tyreRule(state, set(16));
  };
  const laps = race().laps!;
  assert.equal(stopped(laps.slice(1), 0), true);
  assert.equal(stopped(laps.slice(1), 1), null);
  assert.equal(stopped(laps, 1), true);
  assert.equal(stopped(laps.slice(1).map((l) => (l.lap === 5 ? { ...l, stop: true } : l)), 1), true);
  assert.equal(
    f.tyreRuleText(set(16)),
    "Soft again: in a dry race you still need a Medium or a Hard.",
  );
});

// --- the ring ---------------------------------------------------------------------------

test("the ring: one lap of time, clockwise is ahead", () => {
  const state = race([{ gap: 22.5 }, { gap: -22.5 }, { gap: -45 }, { gap: -112.5, lap: 9 }]);
  const r = f.ring(state, null)!;
  assert.equal(r.lap_s, 90);
  const angle = (car: number) => r.cars.find((c) => c.car === car)!.angle;
  near(angle(1), Math.PI / 2);
  near(angle(2), (3 * Math.PI) / 2);
  near(angle(3), Math.PI);
  near(angle(4), (3 * Math.PI) / 2);
  // 20 of 90 s back.
  near(r.landing!.angle, 2 * Math.PI * (1 - 20 / 90));
  assert.equal(r.landing!.forecast.lap, 10);
  // Two cars at one place take two lanes.
  const lane = (car: number) => r.cars.find((c) => c.car === car)!.lane;
  assert.notEqual(lane(2), lane(4));
});

test("the ring shows the same neighbours as the forecast", () => {
  const state = race([
    { gap: 3, pace_ms: 89000 }, { gap: -15 }, { gap: -21, pace_ms: 89200 }, { gap: -22, pace_ms: 90400 },
  ]);
  for (const l of [10, 12, 15]) {
    const r = f.ring(state, l)!;
    const there = f.rejoin(state, l)!;
    const next = r.cars.filter((c) => c.next).map((c) => c.car).sort();
    assert.deepEqual(next, [there.ahead!.car, there.behind!.car].sort());
    for (const g of there.gaps) near(r.cars.find((c) => c.car === g.car)!.gap_s + 20, g.gap_s);
  }
});

test("on the ring no two cars of a lane touch, also around the top", () => {
  // 18 px is 2.3 s here. The driver is at the top, so the middle lane is taken there.
  const r = f.ring(race([{ gap: 0.5 }, { gap: -0.5 }, { gap: 40 }, { gap: 41 }, { gap: 42 }]), null)!;
  const lanes = (cars: number[]) => cars.map((c) => r.cars.find((x) => x.car === c)!.lane);
  assert.deepEqual(new Set(lanes([1, 2])), new Set([1, 2]));
  assert.deepEqual(new Set(lanes([3, 4, 5])), new Set([0, 1, 2]));
});

test("no landing place behind a safety car or in the pits, but the cars stay", () => {
  const state = race([{ gap: 5 }, { gap: -5, pace_ms: null }]);
  for (const s of [change(state, "race", { safety_car: 1 }), change(state, "fast", { pit: 1 })]) {
    const r = f.ring(s, 12)!;
    assert.equal(r.landing, null);
    assert.deepEqual(r.cars.map((c) => c.gap_s).sort(), [-5, 5]);
  }
  assert.equal(f.ring(change(state, "drive", { kind: "practice" }), 12), null);
  state.race!.cars[0]!.pace_ms = null;
  assert.equal(f.ring(state, 12), null);
});

// --- penalties --------------------------------------------------------------------------

test("the place with penalties", () => {
  const at = (mine: number, others: Other[]) => {
    const state = race(others);
    state.race!.cars[0]!.penalty_s = mine;
    return f.withPenalties(state);
  };
  assert.equal(at(0, [{ gap: 2 }, { gap: -2 }]), 2);
  assert.equal(at(3, [{ gap: 2 }, { gap: -2 }]), 3);
  assert.equal(at(3, [{ gap: 2 }, { gap: -3 }]), 2); // level: not ahead
  assert.equal(at(0, [{ gap: 2, penalty_s: 3 }, { gap: -2 }]), 1);
  assert.equal(at(3, [{ gap: 2, penalty_s: 3 }, { gap: -2, penalty_s: 3 }]), 2);
  assert.equal(at(3, [{ gap: 2 }, { gap: -2, out: true }]), 2);
  assert.equal(at(3, [{ gap: 2 }, { gap: -2, penalty_s: null }]), null);
  assert.equal(at(3, [{ gap: 2 }, { gap: null }]), null);
  assert.equal(at(3, [{ gap: 2 }, { gap: null, lap: 7 }]), 2);
  assert.equal(f.withPenalties(NOTHING), null);
});

// --- the stop ---------------------------------------------------------------------------

test("what a stop cost: lap in and lap out against three normal laps", () => {
  const laps = [
    lap(4, { ms: 80000 }), lap(5, { ms: 91000 }), lap(6, { ms: 90000 }),
    lap(7, { ms: 70000, counts: false }), lap(8, { ms: 90500 }),
    lap(9, { ms: 94000, stop: true }), lap(10, { ms: 109000 }),
  ];
  near(f.stopCost(laps, 9), 94 + 109 - 2 * 90.5);
  assert.equal(f.stopCost(laps.slice(0, -1), 9), null);
  assert.equal(f.stopCost(laps.slice(2), 9), null);
  assert.equal(f.stopCost(null, 9), null);
  const slow = laps.map((l) => (l.lap === 10 ? { ...l, why_not: "safety_car" } : l));
  assert.equal(f.stopCost(slow, 9), null);
  assert.equal(f.stopCost(laps, 9, new Set([9])), null);
  assert.equal(f.stopCost(laps, 9, new Set([10])), null);
  near(f.stopCost(laps, 9, new Set([8])), 22);
});

/** One stop: in on lap 10, out on lap 11 with one stop more. */
function stopping() {
  const watch = new f.StopWatch();
  const on = race([{ gap: -10 }, { gap: -25 }]);
  let t = 900;
  const send = (now_ms: number, fast: object, stops = 0, more: Partial<LiveState> = {}) => {
    t += 1;
    const state = { ...change(on, "fast", { t, ...fast }), ...more };
    state.race = { ...state.race!, cars: state.race!.cars.map((c, i) => (i ? c : { ...c!, stops })) };
    return watch.update(state, now_ms);
  };
  return { watch, on, send };
}

test("in the pits the forecast of entering stands still, and is compared afterwards", () => {
  const { send } = stopping();
  assert.equal(send(0, { dist: 4900 }), null);
  const into = send(100, { dist: 5000, pit: 1 })!;
  assert.deepEqual([into.phase, into.lap, into.forecast?.pos], ["pits", 10, 2]);
  // The gaps change in the pits; the forecast doesn't.
  const far: FastCar[] = [[0, 0, 0, 2], [0, 0, 15, 0], [0, 0, 5, 0]];
  assert.equal(send(9000, { lap: 11, pit: 2, dist: 10, cars: far }, 1)!.forecast!.pos, 2);
  assert.equal(send(20000, { lap: 11, pit: 0, pos: 4 }, 1)!.phase, "out");
  assert.equal(send(29900, { lap: 11, pit: 0, pos: 4 }, 1)!.pos, null);
  const done = send(30000, { lap: 11, pit: 0, pos: 3 }, 1)!;
  assert.deepEqual([done.phase, done.pos, done.cost_s], ["done", 3, null]);
  const laps = [...race().laps!, lap(10, { ms: 93000, stop: true }), lap(11, { ms: 108000 })];
  const end = send(120000, { lap: 12, pit: 0, pos: 2 }, 1, { laps })!;
  assert.deepEqual([end.pos, end.cost_s, end.forecast?.loss_s], [3, 21, 20]);
});

test("a safety car on the lap out: what the stop cost isn't known", () => {
  const { send, on } = stopping();
  send(0, {});
  send(100, { pit: 1 });
  send(20000, { lap: 11, pit: 0 }, 1, { race: { ...on.race!, safety_car: 2 } });
  const laps = [...race().laps!, lap(10, { stop: true, why_not: "pit" }), lap(11, { why_not: "pit" })];
  assert.equal(send(120000, { lap: 12, pit: 0 }, 1, { laps })!.cost_s, null);
});

test("through the pits without new tyres there is nothing to compare", () => {
  const { send } = stopping();
  send(0, {});
  send(100, { pit: 1 });
  assert.equal(send(5000, { pit: 0 })!.phase, "out");
  assert.equal(send(15000, { pit: 0 }), null);
});

test("opened in the pits, or behind a safety car, there is no forecast to compare", () => {
  assert.equal(stopping().send(0, { pit: 1 })!.forecast, null);
  const { send, on } = stopping();
  const safety = { race: { ...on.race!, safety_car: 1 } };
  send(0, {}, 0, safety);
  assert.equal(send(100, { pit: 1 }, 0, safety)!.forecast, null);
});

test("a flashback before the stop, and a new drive, forget it", () => {
  const { watch, on, send } = stopping();
  send(0, {});
  assert.notEqual(send(100, { pit: 1 }), null);
  assert.equal(watch.update(change(on, "fast", { t: 850 }), 200), null);
  send(300, {});
  assert.notEqual(send(400, { pit: 1 }), null);
  assert.equal(watch.update(change(on, "drive", { uid: "2" }), 500), null);
});

test("a pause doesn't use up the 10 s", () => {
  const { send } = stopping();
  send(0, {});
  send(100, { pit: 1 });
  send(1000, { pit: 0 }, 1);
  const silent = { state: { state: "silent" as const, silent_s: 60, reading: false } };
  assert.equal(send(60000, { pit: 0 }, 1, silent)!.phase, "out");
  assert.equal(send(60100, { pit: 0 }, 1)!.phase, "out");
  assert.equal(send(70100, { pit: 0 }, 1)!.phase, "done");
});

test("each missing value gives null, never NaN", () => {
  const bad = (value: unknown): boolean =>
    typeof value === "number"
      ? !Number.isFinite(value)
      : value !== null && typeof value === "object" && Object.values(value).some(bad);
  const full = race([{ gap: 5 }, { gap: -5 }]);
  const states: LiveState[] = [];
  for (const kind of ["drive", "fast", "car", "race", "laps"] as const) {
    states.push({ ...full, [kind]: null });
    if (kind === "laps") continue;
    for (const key of Object.keys(full[kind]!)) {
      if (["cars", "uid", "tyres"].includes(key)) continue;
      states.push(change(full, kind, { [key]: null }));
    }
  }
  for (const car of [0, 1]) {
    for (const key of Object.keys(raceCar())) {
      if (key === "out") continue;
      const cars = full.race!.cars.map((c, i) => (i === car ? { ...c!, [key]: null } : c));
      states.push(change(full, "race", { cars }));
    }
  }
  assert.ok(states.length > 50);
  for (const s of states) {
    const results = [
      f.rejoin(s, 12), f.ring(s, 12), f.ring(s, null), f.wearOn(s, 12), f.aroundLaps(s, 12),
      f.withPenalties(s), f.tyreRule(s, set(16)), f.stopLoss(s), new f.StopWatch().update(s, 0),
    ];
    assert.ok(!bad(results));
  }
});

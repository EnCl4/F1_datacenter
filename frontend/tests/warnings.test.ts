import assert from "node:assert/strict";
import test from "node:test";
import type { Plan } from "../src/live/plan.ts";
import { NOTHING, type CarMessage, type LiveState, type RaceMessage } from "../src/live/types.ts";
import { partName, Warnings, warningText } from "../src/live/warnings.ts";

interface Change {
  kind?: string;
  uid?: string;
  status?: string;
  fast?: object;
  car?: Partial<CarMessage> | null;
  race?: Partial<RaceMessage> | null;
  plan?: Plan | null;
  usual?: number | null;
}

/** A quiet race: nothing to warn about. */
function state(c: Change = {}): LiveState {
  return {
    ...NOTHING,
    state: { state: c.status ?? "live", silent_s: 0, reading: false },
    drive: {
      uid: c.uid ?? "1", kind: c.kind ?? "race", length_m: 5000, laps_total: 20, me: 0,
      cars: [{ name: "ME" }, { name: "SMITH" }, { name: "DE JONG" }],
      earlier: { engine_c: c.usual === undefined ? 127 : c.usual },
    },
    fast: {
      t: null, lap: 10, dist: 2500, pit: 0, counts: true, cars: [[0, 0, 0, 0], [0, 0, -1, 0], [0, 0, -1, 0]],
      ...c.fast,
    },
    car: c.car === null ? null : {
      tyres: wear(30), tyre: 16, tyre_age: 9, fuel_laps: 1, engine_c: 127, limiter: false,
      damage: { front_left_wing: 0, floor: 0 }, ...c.car,
    },
    race: c.race === null ? null : {
      cars: [], ahead: null, behind: null, safety_car: 0, yellow_m: null, weather: 0,
      forecast: [], cuts: 0, penalty_s: 0, ...c.race,
    },
  } as unknown as LiveState;
}

const wear = (worst: number) => [10, worst, 10, 10].map((w) => ({ c: 90, psi: 22, wear: w, brake_c: 400 }));

const plan = (lap: number): Plan => ({ uid: "1", stops: 0, lap, set: "16|0|28", by: "engineer" });

/** Sends changes at their times, and gives what the page shows after each. */
function shown(steps: [seconds: number, change: Change][]): string[] {
  const warnings = new Warnings();
  return steps.map(([s, c]) =>
    warnings.update(state(c), 1_000_000 + s * 1000, c.plan ?? null).map(warningText).join(" | "));
}

/** One value after the other, a second apart. */
const walk = <T>(values: T[], change: (value: T) => Change) =>
  shown(values.map((value, i) => [i, change(value)]));

test("a quiet race has no warnings", () => {
  assert.deepEqual(shown([[0, {}], [60, {}]]), ["", ""]);
  assert.deepEqual(new Warnings().update(NOTHING, 0), []);
});

test("1: safety car, real or virtual, but not the formation lap", () => {
  assert.deepEqual(walk([0, 1, 2, 3, 0, null], (safety_car) => ({ race: { safety_car } })), [
    "", "Safety car: no overtaking", "Virtual safety car: no overtaking", "", "", "",
  ]);
});

test("2: yellow flag within 1000 m, until there is none", () => {
  assert.deepEqual(walk([1001, 1000, 1101, 1000, 1100, 420, 3, 0, 4900, 1050, null], (yellow_m) => ({ race: { yellow_m } })), [
    "", "Yellow flag: 1000 m ahead", "", "Yellow flag: 1000 m ahead", "Yellow flag: 1100 m ahead", "Yellow flag: 420 m ahead",
    "Yellow flag: 10 m ahead", "Yellow flag: here", "", "", "",
  ]);
});

test("3: new damage from 5 points within 10 s, for 20 s", () => {
  const at = (s: number, front_left_wing: number, floor = 0): [number, Change] =>
    [s, { car: { damage: { front_left_wing, floor } } }];
  // Damage that was there when the page opened isn't new.
  assert.deepEqual(shown([at(0, 30), at(1, 34)]), ["", ""]);
  assert.deepEqual(shown([at(0, 0), at(1, 4), at(2, 5), at(21.9, 5), at(22, 5)]), [
    "", "", "New damage: front wing left 5 %", "New damage: front wing left 5 %", "",
  ]);
  assert.equal(shown([at(0, 0), at(6, 3), at(10, 5)])[2], "New damage: front wing left 5 %");
  // Slow: 5 points, but in more than 10 s.
  assert.deepEqual(shown([at(0, 0), at(6, 3), at(10.1, 5)]), ["", "", ""]);
  // More on top starts the 20 s again; the worst part is named.
  assert.deepEqual(shown([at(0, 0), at(1, 7), at(2, 22, 6), at(21.5, 22, 6), at(22, 22, 6)]), [
    "", "New damage: front wing left 7 %", "New damage: front wing left 22 %",
    "New damage: front wing left 22 %", "",
  ]);
  // Repaired.
  assert.deepEqual(shown([at(0, 0), at(1, 22), at(2, 0)]), ["", "New damage: front wing left 22 %", ""]);
});

test("the names of the parts, however the message writes them", () => {
  assert.deepEqual(
    ["front_right_wing_damage", "damage_gearbox", "gear_box", "floor", "engine_mguh"].map(partName),
    ["front wing right", "gearbox", "gearbox", "floor", "engine mguh"],
  );
});

test("4: a penalty, for 20 s, with the seconds it added", () => {
  const at = (s: number, penalty_s: number | null): [number, Change] => [s, { race: { penalty_s } }];
  assert.deepEqual(shown([at(0, 3), at(1, 6), at(20.9, 6), at(21, 6), at(22, null), at(23, 6)]), [
    "", "Penalty: 3 s", "Penalty: 3 s", "", "", "",
  ]);
});

test("5 and 7: the plan, from the lap before until the stop", () => {
  const on = (lap: number, pit: number | null, p: Plan | null): Change => ({ fast: { lap, pit }, plan: p });
  const p = plan(12);
  assert.deepEqual(walk([on(10, 0, p), on(11, 0, p), on(12, 0, p), on(13, 0, p), on(13, 0, null)], (c) => c), [
    "", "Stop next lap: Soft", "Stop this lap: Soft", "Planned lap passed: lap 12", "",
  ]);
  // Across a stop: the line is in the pits, and "passed" never shows.
  assert.deepEqual(walk([on(12, 0, p), on(12, 1, p), on(13, 2, p), on(13, 1, null), on(13, 0, null)], (c) => c), [
    "Stop this lap: Soft", "In the pits: limiter off", "In the pits: limiter off",
    "In the pits: limiter off", "",
  ]);
  // Out without new tyres: the plan is still there.
  assert.deepEqual(walk([on(13, 1, p), on(13, 0, p)], (c) => c)[1], "Planned lap passed: lap 12");
  assert.deepEqual(shown([[0, { fast: { pit: 1 }, car: { limiter: true } }]]), ["In the pits: limiter on"]);
  assert.deepEqual(shown([[0, { ...on(11, 0, p), kind: "practice" }]]), [""]);
});

test("6: rain and dry, counted down between two forecasts", () => {
  const at = (s: number, now: number, later: number[], more = {}): [number, Change] => [s, {
    race: {
      weather: now, ...more,
      forecast: [0, 5, 10, 15, 30, 45].map((min, i) => ({ min, weather: i ? later[i - 1] : now, rain_pct: 30 })),
    },
  }];
  const dry = [0, 1, 2, 2, 2];
  assert.deepEqual(shown([
    at(0, 2, [2, 2, 2, 2, 3]), // 45 min: too far
    at(1, 2, [2, 2, 2, 3, 3]),
    at(901, 2, [2, 2, 3, 3, 3]),
    at(1201, 2, [2, 3, 3, 3, 3]),
    at(1321, 2, [2, 3, 3, 3, 3]),
    at(1501, 2, [3, 3, 3, 3, 3]),
    at(1795, 2, [3, 3, 3, 3, 3]),
    at(1801, 3, [3, 3, 3, 3, 3]),
    at(1802, 3, dry),
    at(1803, 2, dry),
  ]), [
    "", "Rain in 30 min", "Rain in 15 min", "Rain in 10 min", "Rain in 8 min", "Rain in 5 min",
    "Rain in 1 min", "", "Dry in 5 min", "",
  ]);
  // Late: not below the 5 min that the game still calls dry.
  assert.deepEqual(shown([at(0, 0, [0, 3, 3, 3, 3]), at(500, 0, [0, 3, 3, 3, 3])]), ["Rain in 10 min", "Rain in 5 min"]);
  const far: Change = { race: { forecast: [{ min: 31, weather: 3, rain_pct: 30 }] } };
  assert.deepEqual(shown([[0, far]]), [""]);
  // Withdrawn.
  assert.deepEqual(shown([at(0, 0, [0, 3, 3, 3, 3]), at(9, 0, dry)]), ["Rain in 10 min", ""]);
  assert.deepEqual(shown([at(0, 0, [0, 3, 3, 3, 3], { forecast_approx: true })]), ["Maybe rain in 10 min"]);
  assert.deepEqual(shown([at(0, 0, [], { forecast: null })]), [""]);
});

test("8: fuel from -0.1 laps until +0.1", () => {
  const laps = (values: (number | null)[], kind = "race") => walk(values, (fuel_laps) => ({ kind, car: { fuel_laps } }));
  assert.deepEqual(laps([-0.09, -0.1, -0.6, 0.09, 0.1, -0.09, null]), [
    "", "Fuel: 0.1 laps short", "Fuel: 0.6 laps short", "Fuel: only just enough", "", "", "",
  ]);
  assert.deepEqual(laps([-3], "trial"), [""]);
});

test("9: the engine 10 above the usual for 5 s, until less than 7", () => {
  const at = (s: number, engine_c: number | null): [number, Change] => [s, { car: { engine_c } }];
  const hot = "Engine hot: 138 °C, usually 127";
  assert.deepEqual(shown([at(0, 138), at(4.9, 138), at(5, 138), at(6, 134), at(7, 133.9), at(8, 138)]), [
    "", "", hot, "Engine hot: 134 °C, usually 127", "", "",
  ]);
  // Short peaks don't add up.
  assert.deepEqual(shown([at(0, 137), at(4, 136), at(6, 137), at(10, 137), at(11, 137)]).map(Boolean), [
    false, false, false, false, true,
  ]);
  assert.deepEqual(shown([[0, { usual: null, car: { engine_c: 150 } }], [9, { usual: null, car: { engine_c: 150 } }]]), ["", ""]);
});

test("10: worn tyres from 70 %, until there are new ones", () => {
  const at = (worst: number, tyre_age: number, more = {}): Change => ({ car: { tyres: wear(worst), tyre_age, ...more } });
  assert.deepEqual(walk([at(69.9, 20), at(70, 20), at(69, 20), at(71, 21), at(0, 0)], (c) => c), [
    "", "Tyres worn: 70 %", "Tyres worn: 69 %", "Tyres worn: 71 %", "",
  ]);
  assert.deepEqual(walk([at(50, 20, { tyre_laps: 1 }), at(52, 21, { tyre_laps: 0 }), at(0, 0, { tyre_laps: 28 })], (c) => c), [
    "", "Tyres past their laps: 21 laps old", "",
  ]);
  // Another type is a new set too.
  assert.deepEqual(walk([at(75, 0), at(0, 0, { tyre: 17 })], (c) => c), ["Tyres worn: 75 %", ""]);
});

test("11: a car behind, close and closer than a lap ago", () => {
  const at = (gap: number | null, change: number | null, car = 1): Change =>
    ({ race: { behind: { car, gap, change, line: [] } } });
  const close = (gap: string, name = "Smith") => `${name} is close: ${gap} s behind`;
  assert.deepEqual(walk([
    at(1.2, -0.3), at(1.19, -0.14), at(1.19, null), at(1.19, -0.15), at(0.8, 0.2), at(1.5, 0.4),
    at(1.51, 0.4), at(1.4, -0.4),
  ], (c) => c), ["", "", "", close("1.2"), close("0.8"), close("1.5"), "", ""]);
  // Another car starts from the beginning.
  assert.deepEqual(walk([at(1, -0.2), at(1.4, -0.2, 2), at(1, -0.2, 2), at(null, null, 2)], (c) => c), [
    close("1.0"), "", close("1.0", "De Jong"), "",
  ]);
  const pits: Change = { ...at(1, -0.5), fast: { cars: [[0, 0, 0, 0], [0, 0, -1, 1]] } };
  assert.deepEqual(shown([[0, pits]]), [""]);
});

test("12: a lap that doesn't count, until the next one", () => {
  const laps = [[true, null], [false, "invalidated"], [true, null], [null, null], [false, "pit"], [false, "first_lap"]];
  assert.deepEqual(walk(laps, ([counts, why_not]) => ({ fast: { counts, why_not } })), [
    "", "This lap doesn't count: track limits", "", "", "", "",
  ]);
});

test("13: two of three cutting warnings, in a race", () => {
  const cuts = (values: (number | null)[], kind = "race") => walk(values, (n) => ({ kind, race: { cuts: n } }));
  const next = "Track limits: the next warning gives 3 s";
  assert.deepEqual(cuts([0, 1, 2, 3, 4, 5, 6, null]), ["", "", next, "", "", next, "", ""]);
  assert.deepEqual(cuts([2], "practice"), [""]);
});

test("all at once are in the order of the design", () => {
  const p = plan(11);
  const before: Change = { plan: p };
  const all: Change = {
    plan: p,
    fast: { counts: false, why_not: "invalidated" },
    car: { damage: { floor: 9 }, fuel_laps: -1, engine_c: 140, tyres: wear(80) },
    race: {
      safety_car: 1, yellow_m: 100, penalty_s: 3, weather: 0, cuts: 2,
      forecast: [{ min: 10, weather: 3, rain_pct: 30 }],
      behind: { car: 1, gap: 0.5, change: -0.5, line: [] },
    },
  };
  const warnings = new Warnings();
  [[0, before], [1, all]].forEach(([s, c]) => warnings.update(state(c as Change), (s as number) * 1000, p));
  assert.deepEqual(warnings.update(state(all), 6000, p).map((w) => w.id), [
    "safety_car", "yellow", "damage", "penalty", "rain", "stop_next", "fuel", "engine",
    "tyres_worn", "close", "lap", "cuts",
  ]);
  assert.equal(warnings.update(state({ ...all, plan: plan(10) }), 6100, plan(10))[4].id, "stop_now");
});

test("two at once: one leaves, the other stays", () => {
  assert.deepEqual(shown([
    [0, { race: { yellow_m: 500 }, car: { fuel_laps: -0.6 } }],
    [1, { car: { fuel_laps: -0.6 } }],
  ]), ["Yellow flag: 500 m ahead | Fuel: 0.6 laps short", "Fuel: 0.6 laps short"]);
});

test("a value that trembles at a limit changes nothing", () => {
  const tremble = (low: Change, high: Change) => {
    const warnings = new Warnings();
    let changes = 0;
    let on: boolean | null = null;
    for (let i = 0; i < 400; i += 1) {
      const now = warnings.update(state(i % 2 ? low : high), i * 50).length > 0;
      if (on !== null && now !== on) changes += 1;
      on = now;
    }
    return changes;
  };
  const behind = (gap: number, change: number) => ({ race: { behind: { car: 1, gap, change, line: [] } } });
  assert.ok(tremble({ car: { fuel_laps: -0.11 } }, { car: { fuel_laps: -0.09 } }) <= 1);
  assert.ok(tremble({ car: { fuel_laps: 0.09 } }, { car: { fuel_laps: 0.11 } }) <= 1);
  assert.ok(tremble({ car: { engine_c: 136 } }, { car: { engine_c: 137 } }) <= 1);
  assert.ok(tremble({ car: { tyres: wear(69.9) } }, { car: { tyres: wear(70.1) } }) <= 1);
  assert.ok(tremble(behind(1.19, -0.2), behind(1.21, -0.1)) <= 1);
  assert.ok(tremble({ race: { yellow_m: 999 } }, { race: { yellow_m: 1001 } }) <= 1);
});

test("a flashback and a new drive forget what was before", () => {
  const damaged = { damage: { floor: 30 } };
  const warnings = new Warnings();
  const texts = (c: Change, now: number) => warnings.update(state(c), now).map(warningText);
  texts({ fast: { t: 100 } }, 0);
  assert.equal(texts({ fast: { t: 101 }, car: damaged, race: { penalty_s: 3 } }, 1000).length, 2);
  assert.deepEqual(texts({ fast: { t: 90 } }, 2000), []);
  // The other drive already had damage and a penalty.
  assert.deepEqual(texts({ uid: "2", fast: { t: 500 }, car: damaged, race: { penalty_s: 9 } }, 3000), []);
});

test("in a pause the warnings stay, and their time stands still", () => {
  const hit: Change = { race: { penalty_s: 3 } };
  assert.deepEqual(shown([
    [0, {}], [1, hit], [300, { ...hit, status: "silent" }], [301, hit], [320, hit],
  ]), ["", "Penalty: 3 s", "Penalty: 3 s", "Penalty: 3 s", ""]);
  assert.deepEqual(shown([[0, { status: "waiting", race: { safety_car: 1 } }]]), [""]);
});

test("missing messages give no warning and no error", () => {
  const p = plan(10);
  for (const c of [{ car: null }, { race: null }, { car: { tyres: [], damage: null } }] as Change[]) {
    assert.deepEqual(shown([[0, { ...c, plan: p }]]), ["Stop this lap: Soft"]);
  }
  assert.deepEqual(new Warnings().update({ ...state(), fast: null }, 0, p), []);
});

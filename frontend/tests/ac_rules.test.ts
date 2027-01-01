import assert from "node:assert/strict";
import test from "node:test";
import {
  AcWarnings,
  bestAcLap,
  cornerNames,
  mapView,
  normalizeAc,
  pointAt,
  shade,
  thinShape,
  type Point,
} from "../src/live/ac.ts";
import { warningText } from "../src/live/warnings.ts";
import { ac, CAR, DRIVE, STATE, type Change } from "./ac_drive.ts";

/** Sends changes at their times, and gives what the page shows after each. */
function shown(steps: [seconds: number, change: Change, status?: string][]): string[] {
  const warnings = new AcWarnings();
  return steps.map(([s, change, status]) =>
    warnings
      .update({ ...STATE, state: (status ?? "live") as "live" }, ac(change), 1_000_000 + s * 1000)
      .map(warningText)
      .join(" | "));
}

const damage = (...values: (number | null)[]): Change => ({ car: { damage: values } });
const spare = (fuel_spare: number | null): Change => ({ car: { fuel_spare, damage: null } });
const off = (lap: number | null, why_not: string | null): Change => ({
  fast: { lap, counts: why_not === null, why_not },
  car: { damage: null, fuel_spare: 1 },
});

test("what a message leaves out is null, never 0 or missing", () => {
  const fast = normalizeAc("fast", {})!;
  assert.equal(Object.values(fast).filter((v) => v !== null).length, 1); // paused: false
  const car = normalizeAc("car", {})!;
  assert.ok(Object.values(car).every((v) => v === null));
  assert.equal(normalizeAc("car", { tyres: [] })!.tyres!.length, 4);
  assert.equal(normalizeAc("car", { tyres: [] })!.tyres![3].psi, null);
  assert.equal(normalizeAc("car", { damage: [0, null] })!.damage![1], null);
  const race = normalizeAc("race", {})!;
  assert.deepEqual(race, { place: null, place_at: null, start_place: null, finished: false, reference: null });
  const drive = normalizeAc("drive", { uid: "1", game: "assetto_corsa" })!;
  assert.equal(drive.kind, null);
  assert.equal(drive.shape, null);
  assert.equal(drive.corners, null);
  assert.equal(normalizeAc("drive", { ...DRIVE, kind: "hotlap" })!.kind, null);
  assert.deepEqual(normalizeAc("laps", null), []);
  assert.equal(normalizeAc("laps", [{ lap: 1 }])![0].sectors, null);
  assert.equal(normalizeAc("fast", null), null);
});

test("new damage: a value rises by 1 or more, for 20 s", () => {
  const at = (s: number, ...values: number[]): [number, Change] => [s, damage(...values)];
  // Damage that was there when the page opened isn't new.
  assert.deepEqual(shown([at(0, 30, 0), at(1, 30.5, 0), at(2, 30.9, 0)]), ["", "", ""]);
  // Small steps add up to new damage once they reach 1.
  assert.deepEqual(shown([at(0, 0), at(1, 0.4), at(2, 0.9), at(3, 1), at(22.9, 1), at(23, 1)]), [
    "", "", "", "New damage", "New damage", "",
  ]);
  // A second hit starts the 20 s again; a repair makes the next damage new.
  assert.deepEqual(shown([at(0, 0, 0), at(1, 2, 0), at(15, 2, 2), at(34, 2, 2), at(35, 2, 2), at(36, 0, 0), at(37, 1, 0)]), [
    "", "New damage", "New damage", "New damage", "", "", "New damage",
  ]);
  assert.deepEqual(shown([[0, damage(null, 0)], [1, damage(5, 0)], [2, { car: null }], [3, damage(5, 0)]]), ["", "", "", ""]);
});

test("the 20 s don't run in a pause or while nothing arrives", () => {
  const hit: Change = damage(3);
  const paused: Change = { ...hit, fast: { paused: true } };
  assert.deepEqual(
    shown([[0, damage(0)], [1, hit], [2, paused], [60, paused], [61, hit], [70, hit], [80, hit]]),
    ["", "New damage", "New damage", "New damage", "New damage", "New damage", "New damage"].map((w, i) => (i === 6 ? "" : w)),
  );
  assert.deepEqual(
    shown([[0, damage(0)], [1, hit], [100, hit, "silent"], [101, hit], [119, hit], [121, hit]]),
    ["", "New damage", "New damage", "New damage", "New damage", ""],
  );
});

test("fuel short: starts at -0.1 laps to spare, ends at +0.1", () => {
  const walk = [2, -0.09, -0.1, 0, 0.09, 0.1, -0.05, -0.6, null, 0].map(
    (v, i): [number, Change] => [i, spare(v)],
  );
  assert.deepEqual(shown(walk), [
    "", "", "Fuel: 0.1 laps short", "Fuel: only just enough", "Fuel: only just enough", "", "",
    "Fuel: 0.6 laps short", "", "",
  ]);
});

test("a lap off the track, until the next lap", () => {
  const steps: Change[] = [
    off(3, null), off(3, "off_track"), off(3, "pit"), off(3, "off_track"), off(4, null),
    off(5, "first_lap"), off(6, "off_track"), off(null, null),
  ];
  const text = "This lap doesn't count: off the track";
  assert.deepEqual(shown(steps.map((c, i): [number, Change] => [i, c])), ["", text, text, text, "", "", text, ""]);
});

test("most important first, and nothing without a drive", () => {
  const all: Change = { car: { damage: [0], fuel_spare: 1 } };
  const bad: Change = { car: { damage: [4], fuel_spare: -2 }, fast: { counts: false, why_not: "off_track" } };
  assert.deepEqual(shown([[0, all], [1, bad]]), [
    "", "New damage | Fuel: 2.0 laps short | This lap doesn't count: off the track",
  ]);
  assert.deepEqual(shown([[0, bad, "waiting"]]), [""]);
  // Another drive: nothing of the one before stays.
  assert.deepEqual(shown([[0, all], [1, bad], [2, { ...all, drive: { uid: "9" } }]])[2], "");
  assert.deepEqual(new AcWarnings().update(null, { ...ac(), drive: null }, 0), []);
  assert.equal(CAR.damage.length, 5);
});

test("the best lap of the drive counts and has a time", () => {
  const laps = normalizeAc("laps", [
    { lap: 1, ms: 80000, counts: false }, { lap: 2, ms: 92000, counts: true },
    { lap: 3, ms: null, counts: true }, { lap: 4, ms: 91000, counts: true }, { lap: 5, ms: 90000, counts: null },
  ]);
  assert.equal(bestAcLap(laps)!.lap, 4);
  assert.equal(bestAcLap([]), null);
  assert.equal(bestAcLap(null), null);
});

test("the shade follows the number only", () => {
  assert.deepEqual([20, 84.9, 85, 94.9, 95, 140, null].map(shade), [1, 1, 2, 2, 4, 4, null]);
});

test("a long shape is thinned, with its last point", () => {
  const long = Array.from({ length: 8001 }, (_, i): Point => [i, 0]);
  const thin = thinShape(long);
  assert.ok(thin.length <= 1501);
  assert.deepEqual([thin[0], thin.at(-1)], [[0, 0], [8000, 0]]);
  assert.deepEqual(thinShape([[1, 1]]), [[1, 1]]);
  assert.deepEqual(thinShape([]), []);
});

test("the map fits the box, closed or open, and none without a shape", () => {
  const square: Point[] = [[0, 0], [100, 0], [100, 100], [0, 100]];
  const view = mapView(square, true, 300, 200, 20)!;
  assert.deepEqual([view.x(0), view.x(100), view.y(0), view.y(100)], [70, 230, 20, 180]);
  assert.ok(view.path.endsWith("Z"));
  assert.ok(!mapView(square, false, 300, 200, 20)!.path.endsWith("Z"));
  assert.equal(mapView(null, true, 300, 200), null);
  assert.equal(mapView(square, true, 0, 0), null);
  assert.equal(mapView([[0, 0], [1, 1]], true, 300, 200), null);
  // Half the way round a closed square is the opposite corner; an open one has no last side.
  assert.deepEqual(pointAt(square, true, 0.5).at, [100, 100]);
  assert.deepEqual(pointAt(square, false, 0.5).at, [100, 50]);
  assert.deepEqual(pointAt(square, true, 1).at, [0, 0]);
});

test("names of corners are beside the road and don't cover each other", () => {
  const circle = Array.from({ length: 200 }, (_, i): Point => {
    const a = (i / 200) * 2 * Math.PI;
    return [1000 * Math.cos(a), 1000 * Math.sin(a)];
  });
  const view = mapView(circle, true, 700, 400, 40)!;
  const corner = (name: string | null, from_m: number, to_m: number) => ({ name, from_m, to_m });
  const names = cornerNames(
    [
      corner("First turn", 0, 400), corner("Same place", 0, 400), corner("Over the line", 3900, 100),
      corner(null, 2000, 2100), corner("A very long name of a corner ".repeat(5), 1000, 1200),
    ],
    4000, view, true, 700, 400,
  );
  const found = names.map((n) => n.name);
  assert.ok(found.includes("First turn"));
  assert.ok(!found.some((n) => n.startsWith("A very long")), "a name that doesn't fit is left out");
  for (const a of names) {
    assert.ok(a.box[0] >= 0 && a.box[2] <= 700 && a.box[1] >= 0 && a.box[3] <= 400);
    assert.ok(!view.points.some(([x, y]) => x > a.box[0] && x < a.box[2] && y > a.box[1] && y < a.box[3]));
    for (const b of names) {
      if (a !== b) assert.ok(a.box[2] <= b.box[0] || b.box[2] <= a.box[0] || a.box[3] <= b.box[1] || b.box[3] <= a.box[1]);
    }
  }
  assert.deepEqual(cornerNames(null, 4000, view, true, 700, 400), []);
  assert.deepEqual(cornerNames([corner("First turn", 0, 400)], null, view, true, 700, 400), []);
});

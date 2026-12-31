import assert from "node:assert/strict";
import test from "node:test";
import type { Drive, SetupRun } from "../src/api.ts";
import * as setups from "../src/pages/car/setups.ts";
import * as values from "../src/pages/car/values.ts";

const corners = <T>(fl: T, fr: T, rl: T, rr: T) => ({ fl, fr, rl, rr });

test("a value that never changes, also when front and rear differ", () => {
  const same = corners([22.7, 22.7], [22.7, 22.7], [20.3, 20.3], [20.3, 20.3]);
  assert.deepEqual(values.fixedTyres(same), corners(22.7, 22.7, 20.3, 20.3));
  assert.equal(values.fixedTyres({ ...same, rr: [20.3, 20.4] }), null);
  // One lap alone says nothing about a change.
  assert.equal(values.fixedTyres(corners([1], [1], [1], [1])), null);
  assert.equal(values.fixedTyres(corners([null], [], [], [])), null);
});

test("the sentences of the tyres", () => {
  assert.equal(
    values.tyreSentence("core", 5, corners(96.4, 90, null, 88)),
    "Front left is hottest on lap 5: 96 °C.",
  );
  assert.equal(
    values.tyreSentence("brake", 5, corners(1085.2, 1085, 900, 900)),
    "Front left and front right brakes are hottest on lap 5: 1085 °C.",
  );
  assert.equal(
    values.tyreSentence("wear", 9, corners(1, 2, 3, 12)),
    "Rear right is most worn: 12 % after lap 9.",
  );
  assert.equal(
    values.tyreSentence("surface", 2, corners(null, null, null, null)),
    "There is no value of this kind for lap 2.",
  );
  assert.equal(
    values.fixedSentences("core", corners(100, 100, 100, 100)).title,
    "The game kept every tyre at 100 °C in this drive.",
  );
  assert.equal(values.fixedSentences("wear", corners(0, 0, 0, 0)).title, "Tyre wear is off in this drive.");
  assert.equal(
    values.fixedSentences("pressure", corners(22.7, 22.7, 20.3, 20.3)).detail,
    "Front left 22.7 psi, front right 22.7 psi, rear left 20.3 psi and rear right 20.3 psi.",
  );
});

test("the stretches of the map have one colour each and leave gaps", () => {
  const metres = [0, 16, 32, 48, 64];
  const runs = values.heatRuns(metres, [80, 80, null, 90, 90], [80, 90]);
  assert.deepEqual(
    runs.map((r) => [r.from, r.to]),
    [
      [0, 32],
      [48, 64],
    ],
  );
  assert.equal(runs[1].colour, values.heat(1));
  assert.equal(values.peakMetre(metres, [80, null, 95, 95, 90]), 32);
  assert.equal(values.peakMetre(metres, [null, null]), null);
});

const drive = (uid: string, day: number, best: number | null): Drive =>
  ({
    session_uid: uid,
    started_at: `2026-01-0${day}T10:00:00`,
    track_id: 1,
    track_name: "Somewhere",
    session_type_name: "Race",
    formula: 0,
    car_type_name: "F1 2023",
    best_lap_number: best,
    best_lap_ms: best === null ? null : 90000 + day,
  }) as Drive;

const run = (uid: string, id: string, from: number, to: number, wing = 1): SetupRun => ({
  session_uid: uid,
  setup_id: id,
  from_lap: from,
  to_lap: to,
  values: { front_wing: wing },
});

test("setups are named by how many drives used them, then by the first of them", () => {
  const drives = [drive("3", 3, 2), drive("2", 2, 1), drive("1", 1, null)];
  const runs = [run("3", "new", 1, 1), run("3", "two", 2, 4, 2), run("2", "two", 1, 3, 2), run("1", "old", 1, 5)];
  const named = setups.nameSetups(runs, drives);
  assert.deepEqual(
    named.map((s) => [s.letter, s.id]),
    [
      ["A", "two"],
      ["B", "old"],
      ["C", "new"],
    ],
  );
  // The best lap, else the last lap.
  assert.equal(setups.setupOfDrive(runs, drives[0]), "two");
  assert.equal(setups.setupOfDrive(runs, drives[2]), "old");
  // The best lap of drive 3 was driven with "two", so "new" has none.
  assert.equal(setups.driveGroups(named[2], runs)[0].bestMs, null);
  assert.equal(setups.driveGroups(named[0], runs)[0].bestMs, 90002);
  assert.deepEqual([...setups.differences(named[0], named[1])], ["front_wing"]);
});

test("the laps of a setup in words", () => {
  assert.equal(setups.lapsText([{ from_lap: 5, to_lap: 5 }]), "lap 5");
  assert.equal(
    setups.lapsText([
      { from_lap: 9, to_lap: 12 },
      { from_lap: 1, to_lap: 5 },
    ]),
    "laps 1 to 5 and 9 to 12",
  );
});

test("Assetto Corsa gives the surface in three parts", () => {
  assert.deepEqual(values.metricsOf(true), ["core", "surface_in", "surface", "surface_out", "brake", "pressure", "wear"]);
  assert.deepEqual(values.metricsOf(false), ["core", "surface", "brake", "pressure", "wear"]);
  assert.equal(values.metricInfo("surface", true).name, "Middle surface temperature");
  assert.equal(values.metricInfo("surface", false).name, "Surface temperature");
  assert.equal(values.notAvailable("brake"), "Brake temperature is not available for this car.");
});

test("damage of Assetto Corsa is only said as yes or no", () => {
  assert.equal(values.damageWords([0, 0, 0, 0, 0]), "No damage");
  assert.equal(values.damageWords([0, 0, 3.5, 0, 0]), "Damaged");
  assert.equal(values.damageWords(null), null);
  assert.equal(values.damageWords(undefined), null);
});

import assert from "node:assert/strict";
import test from "node:test";
import {
  AcWarnings,
  CornerFlash,
  cornerNames,
  mapView,
  normalizeAc,
  stretch,
  type Point,
} from "../src/live/ac.ts";
import { LiveStore, type Source } from "../src/live/stream.ts";
import { warningText } from "../src/live/warnings.ts";
import {
  bestCornerLabel,
  coachSentence,
  coachTitle,
  comparedLines,
  cornerLabel,
  cornerSentences,
  firstSentence,
  lossWords,
  paceLaps,
  paceWords,
  pressureLine,
  pressureNote,
} from "../src/pages/live/ac/words.ts";
import { ac, COACH, COACH_TYRE, DRIVE, FAST, RACE, STATE, ZONE, type Change } from "./ac_drive.ts";

const coach = (change: object = {}) => normalizeAc("coach", { ...COACH, ...change })!;
const zone = (change: object = {}) => coach({ lost: [{ ...ZONE, ...change }] }).lost[0];
const race = (change: object = {}) => normalizeAc("race", { ...RACE, ...change })!;

test("the coach's message: what is left out is null or empty", () => {
  const empty = normalizeAc("coach", {})!;
  assert.deepEqual([empty.lost, empty.best, empty.tyres, empty.pace_s, empty.lap], [[], null, null, null, null]);
  assert.equal(normalizeAc("coach", null), null);
  assert.equal(normalizeAc("coach", { lost: [{ zone: 1 }] })!.lost.length, 0);
  assert.equal(normalizeAc("coach", { tyres: [] })!.tyres![3].psi.diff, null);
});

// --- the sentences ---------------------------------------------------------------------------

test("the corner: its name or number, its loss and what was different", () => {
  assert.equal(cornerLabel(zone()), "Esses 2");
  assert.equal(cornerLabel(zone({ name: null })), "Corner 4, at 1,488 m");
  assert.equal(bestCornerLabel(zone({ name: "Hairpin" })), "Best corner: Hairpin");
  assert.equal(bestCornerLabel(zone({ name: null })), "Best corner: corner 4, at 1,488 m");
  assert.equal(lossWords(zone()), "+0.14 s");
  assert.equal(lossWords(zone({ loss_ms: -80 })), "−0.08 s");
  assert.deepEqual(cornerSentences(zone()), [
    "You braked 9 m earlier.", "Lowest speed 5 km/h less.", "Full throttle 12 m later.",
  ]);
  assert.deepEqual(cornerSentences(zone({ brake_m: 9, slowest_kph: 5, throttle_m: -12 })), [
    "You braked 9 m later.", "Lowest speed 5 km/h more.", "Full throttle 12 m earlier.",
  ]);
  const same = zone({ brake_m: null, slowest_kph: null, throttle_m: null });
  assert.deepEqual(cornerSentences(same), []);
  assert.equal(firstSentence(same), "No clear difference in braking, speed or throttle");
  assert.equal(firstSentence(zone()), "You braked 9 m earlier");
  assert.equal(firstSentence(zone({ brake_m: null })), "Lowest speed 5 km/h less");
});

test("without corners there is one sentence that says why", () => {
  const said = (change: object) => coachSentence(coach({ lost: [], best: null, ...change }), race());
  assert.equal(said({ why_none: "no_reference" }), "No advice for lap 3: there was no lap yet to compare it with.");
  assert.equal(said({ why_none: "pit" }), "No advice for lap 3: it went through the pits.");
  assert.equal(said({ why_none: "off_track" }), "No advice for lap 3: you went off the track.");
  assert.equal(said({ why_none: "incomplete" }), "No advice for lap 3: it isn't recorded in full.");
  assert.equal(said({ why_none: "first_lap" }), "No advice for lap 3: it is the first lap of a race, with a standing start.");
  assert.equal(said({ why_none: "something new" }), "No advice for lap 3.");
  assert.equal(said({}), "No clear difference in time in any corner of lap 3.");
  assert.equal(said({ best: COACH.best }), "No corner of lap 3 cost you clear time.");
  assert.equal(coachSentence(coach(), race()), "");
  assert.equal(coachSentence(null, race()), "After your first full lap: the corners that cost you the most time.");
  assert.equal(coachSentence(null, race({ finished: true })), "The race is over. No lap was compared.");
  assert.equal(coachTitle(race()), "Work on this next lap");
  assert.equal(coachTitle(race({ finished: true })), "Your last lap");
});

test("which laps were compared, and what differs", () => {
  assert.deepEqual(comparedLines(coach()), ["Lap 3 against lap 2 of this drive", "Tyre age: 1 lap, now 2 laps"]);
  assert.deepEqual(comparedLines(coach({ differs: [] })), ["Lap 3 against lap 2 of this drive", "Nothing differs in its conditions"]);
  assert.deepEqual(comparedLines(coach({ why_none: "pit" })), []);
  assert.deepEqual(comparedLines(null), []);
});

test("the pace: slower, faster, steady or not yet", () => {
  const of = (pace_s: number | null, pace_laps = 6) => paceWords(coach({ pace_s, pace_laps }));
  assert.equal(of(0.12), "0.12 s slower with each lap");
  assert.equal(of(-0.15), "0.15 s faster with each lap");
  for (const steady of [0, 0.03, -0.03]) assert.equal(of(steady), "Your laps are steady");
  assert.equal(of(0.031), "0.03 s slower with each lap");
  assert.equal(of(null, 2), "Pace comes after 4 counting laps (2 so far)");
  assert.equal(paceWords(null), "Pace comes after 4 counting laps");
});

test("the pace line is of the newest counting laps up to the coach's lap", () => {
  const laps = normalizeAc("laps", [1, 2, 3, 4, 5, 6].map((lap) => ({ lap, ms: 90000 + lap, counts: lap !== 3 })))!;
  const of = (change: object) => paceLaps(laps, coach(change)).map((l) => l.lap);
  assert.deepEqual(of({ lap: 6, pace_laps: 4 }), [2, 4, 5, 6]);
  assert.deepEqual(of({ lap: 5, pace_laps: 4 }), [1, 2, 4, 5]);
  assert.deepEqual(of({ lap: 6, pace_s: null }), []);
  assert.deepEqual(paceLaps(null, coach()), []);
});

test("the pressure line is of the last lap alone, and the note says what it is compared with", () => {
  assert.equal(pressureLine(coach(), 0), "Lap 3: 26.5 psi, +0.3 psi");
  const below = { ...COACH_TYRE, psi: { lap: 25, best: 25.4, diff: -0.4 } };
  assert.equal(pressureLine(coach({ tyres: [below] }), 0), "Lap 3: 25.0 psi, −0.4 psi");
  const alone = { ...COACH_TYRE, laps: 2, psi: { lap: 25, best: null, diff: null } };
  assert.equal(pressureLine(coach({ tyres: [alone] }), 0), "Lap 3: 25.0 psi");
  assert.equal(pressureLine(coach({ tyres: null }), 0), "");
  assert.equal(pressureLine(null, 0), "");
  assert.equal(pressureNote(coach()), "Lap average, against your own best laps here with this car and tyre.");
  assert.equal(pressureNote(coach({ tyres: [alone, alone, alone, alone] })), "Not enough best laps with this tyre yet to compare with: 2 of 3.");
  assert.equal(pressureNote(coach({ tyres: null })), "No lap average: the last lap touched the pits or isn't recorded in full.");
  assert.equal(pressureNote(null), "Pressure against your own best laps comes after your first full lap.");
});

// --- the warning -----------------------------------------------------------------------------

/** Four tyres from pairs of differences: pressure in psi and middle surface in °C. */
const tyres = (...diffs: [number | null, number | null][]) =>
  [0, 1, 2, 3].map((i) => ({
    ...COACH_TYRE,
    psi: { lap: 27, best: 25, diff: diffs[i]?.[0] ?? 0 },
    mid_c: { lap: 95, best: 80, diff: diffs[i]?.[1] ?? 0 },
  }));

function warned(...steps: Change[]): string[] {
  const warnings = new AcWarnings();
  return steps.map((change, s) =>
    warnings.update(STATE, ac({ car: { damage: null, fuel_spare: 1 }, ...change }), s * 1000).map(warningText).join(" | "),
  );
}
const with_ = (...diffs: [number | null, number | null][]): Change => ({ coach: { tyres: tyres(...diffs) } });

test("pressure warning: from 2.0 psi until 1.5 psi, without flicker between", () => {
  const values = [1.9, 2.0, 1.9, 2.1, 1.6, 1.5, 1.9, 2.0];
  assert.deepEqual(warned(...values.map((v) => with_([v, 0]))), [
    "",
    "Front left: 2.0 psi above your best laps",
    "Front left: 1.9 psi above your best laps",
    "Front left: 2.1 psi above your best laps",
    "Front left: 1.6 psi above your best laps",
    "",
    "",
    "Front left: 2.0 psi above your best laps",
  ]);
});

test("temperature warning: from 15 °C until 12 °C", () => {
  const values = [14.9, 15, 12.1, 12, 14.9];
  assert.deepEqual(warned(...values.map((v) => with_([0, v]))), [
    "",
    "Front left: middle 15.0 °C above your best laps",
    "Front left: middle 12.1 °C above your best laps",
    "",
    "",
  ]);
});

test("one warning, of the tyre furthest above its limit; a value starts only at its own limit", () => {
  assert.deepEqual(
    warned(
      with_([2.2, 0], [2.6, 0], [0, 16], [0, 0]),
      with_([2.2, 13], [0, 0], [0, 22.5], [0, 0]),
      // The pressure ends; 13 °C never reached 15, so it warns of nothing.
      with_([1.0, 13], [0, 0], [0, 0], [0, 0]),
    ),
    [
      "Front right: 2.6 psi above your best laps",
      "Rear left: middle 22.5 °C above your best laps",
      "",
    ],
  );
});

test("the warning ends without values, and a new drive starts anew", () => {
  const high = with_([2.5, 0]);
  const between = with_([1.8, 0]);
  assert.deepEqual(warned(high, { coach: { tyres: null } }, between), ["Front left: 2.5 psi above your best laps", "", ""]);
  assert.deepEqual(warned(high, with_([null, null]), between)[2], "");
  assert.deepEqual(warned(high, { coach: null }, between)[2], "");
  assert.equal(warned(high, { ...between, drive: { uid: "other" } })[1], "");
});

test("the tyres come last among the warnings", () => {
  const all = warned({ ...with_([2.5, 0]), car: { damage: null, fuel_spare: -1 } })[0].split(" | ");
  assert.deepEqual(all, ["Fuel: 1.0 laps short", "Front left: 2.5 psi above your best laps"]);
});

// --- the corner while driving ----------------------------------------------------------------

/** Steps: seconds, lap being driven, brake, and the lap the coach has spoken of. */
type Step = [s: number, lap: number | null, brake?: number, coachLap?: number | null, more?: Change & { status?: string }];

function flashes(...steps: Step[]): boolean[] {
  const flash = new CornerFlash();
  return steps.map(([s, lap, brake = 0, coachLap = 3, more = {}]) => {
    const state = ac({ ...more, fast: { lap, brake, ...more.fast }, coach: coachLap === null ? null : { lap: coachLap, ...more.coach } });
    const message = { ...STATE, state: (more.status ?? "live") as "live" };
    return flash.update(message, state, 5000 + s * 1000) !== null;
  });
}
const Y = true;
const N = false;

test("the corner shows from the result until 10 s after the line", () => {
  assert.deepEqual(
    flashes([0, 3, 0, 2], [1, 4, 0, 2], [1.3, 4], [5, 4], [10.9, 4], [11, 4], [20, 4]),
    [N, N, Y, Y, Y, N, N],
  );
});

test("it hides while the brake is above 20 %", () => {
  assert.deepEqual(flashes([0, 3], [1, 4], [2, 4, 20], [3, 4, 21], [4, 4, 0]), [N, Y, Y, N, Y]);
});

test("a first corner early after the line: it comes back until it showed for 5 s", () => {
  assert.deepEqual(
    flashes([0, 3], [1, 4, 0, 2], [2, 4], [3, 4, 80], [9, 4, 80], [12, 4], [15, 4], [15.9, 4], [16, 4], [17, 4]),
    // 1 s before the brake, then 4 s more from second 12.
    [N, N, Y, N, N, Y, Y, Y, N, N],
  );
});

test("never later than 30 s after the line", () => {
  assert.deepEqual(flashes([0, 3], [1, 4, 90], [20, 4, 90], [30, 4], [30.9, 4], [31, 4]), [N, N, N, Y, Y, N]);
});

test("a first corner late after the line: 5 s and more before it is enough", () => {
  assert.deepEqual(flashes([0, 3], [1, 4], [8, 4], [9, 4, 90], [12, 4]), [N, Y, Y, N, N]);
});

test("a page opened in the middle of a lap shows nothing for the lap before", () => {
  assert.deepEqual(flashes([0, 4], [1, 4], [5, 4], [6, 5, 0, 3], [6.3, 5, 0, 4]), [N, N, N, N, Y]);
});

test("in a pause the time stands still", () => {
  const paused = { fast: { paused: true } };
  assert.deepEqual(
    flashes([0, 3], [1, 4], [3, 4], [4, 4, 0, 3, paused], [60, 4, 0, 3, paused], [61, 4], [67.9, 4], [68, 4]),
    [N, Y, Y, Y, Y, Y, Y, N],
  );
  assert.deepEqual(flashes([0, 3], [1, 4], [40, 4, 0, 3, { status: "silent" }], [41, 4]), [N, Y, Y, Y]);
});

test("the finish is a line too", () => {
  const done = { race: { finished: true } };
  assert.deepEqual(flashes([0, 3], [1, null, 0, 2, done], [1.3, null, 0, 3, done], [12, null, 0, 3, done]), [N, N, Y, N]);
  // The race message can come first, and the finish doesn't start the time again.
  assert.deepEqual(flashes([0, 3], [1, 3, 0, 3, done], [2, null, 0, 3, done], [12, null, 0, 3, done]), [N, Y, Y, N]);
  assert.deepEqual(flashes([0, null, 0, 3, done], [1, null, 0, 3, done]), [N, N]);
});

test("a new drive, or a lap count that begins anew, starts over", () => {
  const other = { drive: { uid: "other" } };
  assert.deepEqual(flashes([0, 3], [1, 4], [2, 4, 0, 3, other]), [N, Y, N]);
  assert.deepEqual(flashes([0, 3], [1, 4], [2, 1]), [N, Y, N]);
});

test("nothing shows without advice", () => {
  assert.deepEqual(flashes([0, 3], [1, 4, 0, 3, { coach: { lost: [], why_none: "pit" } }], [2, 4, 0, null]), [N, N, N]);
});

test("the store takes the coach's message, and it can be taken back", () => {
  const heard = new Map<string, (event: { data: string }) => void>();
  const source: Source = {
    onopen: null,
    onerror: null,
    addEventListener: (type, listener) => void heard.set(type, listener),
    close: () => {},
  };
  const clock = { now: 0 };
  const store = new LiveStore({ source: () => source, now: () => clock.now, later: () => () => {} });
  store.start();
  source.onopen!();
  const send = (kind: string, data: unknown) => heard.get(kind)!({ data: JSON.stringify(data) });
  send("state", STATE);
  send("drive", DRIVE);
  send("coach", COACH);
  assert.equal(store.ac.coach!.lap, 3);
  send("fast", { ...FAST, lap: 3, brake: 0 });
  assert.equal(store.corner, null);
  clock.now = 1000;
  send("fast", { ...FAST, lap: 4, brake: 0 });
  assert.equal(store.corner!.name, "Esses 2");
  send("coach", null);
  assert.equal(store.ac.coach, null);
  assert.equal(store.corner, null);
  // A drive of the other game takes no coach.
  send("drive", { uid: "f1", kind: "race" });
  send("coach", COACH);
  assert.equal(store.ac.coach, null);
  store.close();
});

// --- the map ---------------------------------------------------------------------------------

const SQUARE: Point[] = [[0, 0], [100, 0], [100, 100], [0, 100]];

test("the part of the circuit that cost time, also over the line", () => {
  assert.equal(stretch(SQUARE, true, 0.125, 0.375), "M50.0 0.0L100.0 0.0L100.0 50.0");
  assert.equal(stretch(SQUARE, true, 0.875, 0.125), "M0.0 50.0L0.0 0.0M0.0 0.0L50.0 0.0");
  // An open road has no way round.
  assert.equal(stretch(SQUARE, false, 0.5, 0.1), "M100.0 50.0L100.0 100.0L0.0 100.0");
});

test("the names of lost corners go first, and their section isn't named twice", () => {
  const view = mapView([[0, 0], [1000, 0], [1000, 1000], [0, 1000]], true, 500, 500, 60)!;
  const corners = [{ name: "Esses", from_m: 400, to_m: 620 }, { name: "Last", from_m: 2000, to_m: 2200 }];
  const names = cornerNames(corners, 4000, view, true, 500, 500, 8, [zone({ at_m: 500 }), zone({ zone: 7, name: null, at_m: 3000 })]);
  assert.deepEqual(names.map((n) => [n.name, n.lost]), [["Esses 2", true], ["Corner 7", true], ["Last", false]]);
});

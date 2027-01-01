import assert from "node:assert/strict";
import test from "node:test";
import type { Drive } from "../src/api.ts";
import * as drives from "../src/drives.ts";

let next = 0;
/** A drive made for the test. Times have no "Z", so they are local times everywhere. */
function drive(started_at: string, more: Partial<Drive> = {}): Drive {
  next += 1;
  return {
    session_uid: String(next),
    started_at,
    track_id: 1,
    track_name: "North Ring",
    session_type_name: "Race",
    session_category: "race",
    formula: 0,
    car_type_name: "F1 2023",
    assists_summary: "no assists",
    num_laps: 5,
    num_full_laps: 4,
    num_counting_laps: 3,
    best_lap_ms: 80000,
    best_lap_number: 2,
    duration_s: 600,
    ...more,
  } as Drive;
}

const ids = (list: Iterable<Drive>) => [...list].map((d) => d.session_uid);

/** Newest first, as the server sends them. */
function library() {
  const e = drive("2026-12-20T10:00:00", { best_lap_ms: 79000 });
  const d = drive("2026-12-15T10:00:00", { num_laps: 1, num_full_laps: 0, num_counting_laps: 0, best_lap_ms: null, best_lap_number: null });
  const c = drive("2026-12-10T10:00:00", {
    track_id: 2, track_name: "Azure Bay", session_type_name: "Time Trial", session_category: "time_trial",
  });
  const b = drive("2026-11-05T10:00:00", { num_laps: 4, num_full_laps: 3, num_counting_laps: 0, best_lap_ms: null, best_lap_number: null });
  const a = drive("2026-11-01T10:00:00", { best_lap_ms: 81000 });
  return { a, b, c, d, e, all: [e, d, c, b, a] };
}

test("full laps come from the list", () => {
  const { a, b, d } = library();
  assert.equal(drives.hasFullLap(a), true);
  assert.equal(drives.hasFullLap(b), true); // full laps, none of which counts
  assert.equal(drives.hasFullLap(d), false); // only the unfinished lap
  assert.equal(drives.hasFullLap(drive("2026-01-01T00:00:00", { num_laps: 1, num_full_laps: 1 })), true);
});

test("the drive that is shown", () => {
  const { d, e, all } = library();
  assert.equal(drives.chosenDrive(all, d.session_uid), d);
  assert.equal(drives.chosenDrive(all, "999"), e);
  assert.equal(drives.chosenDrive(all, null), e);
  assert.equal(drives.chosenDrive([d], "999"), d); // no drive with a full lap
  assert.equal(drives.chosenDrive([], null), null);
  assert.equal(drives.newestWithCountingLap([d, ...all]), e);
  assert.equal(drives.newestWithCountingLap([d]), null);
});

test("earlier and later go through drives with a full lap", () => {
  const { a, b, c, d, e, all } = library();
  assert.equal(drives.earlierDrive(all, e), c);
  assert.equal(drives.earlierDrive(all, d), c);
  assert.equal(drives.laterDrive(all, d), e);
  assert.equal(drives.laterDrive(all, c), e);
  assert.equal(drives.earlierDrive(all, b), a);
  assert.equal(drives.earlierDrive(all, a), null);
  assert.equal(drives.laterDrive(all, e), null);
});

test("filters: circuit, type, dates and drives without a full lap", () => {
  const { a, b, c, d, e, all } = library();
  const f = (more: Partial<drives.DriveFilter>) =>
    ids(drives.filterDrives(all, { ...drives.NO_FILTER, ...more }));
  assert.deepEqual(f({}), ids([e, c, b, a]));
  assert.deepEqual(f({ withoutFullLap: true }), ids(all));
  assert.deepEqual(f({ trackId: 2 }), ids([c]));
  assert.deepEqual(f({ category: "time_trial" }), ids([c]));
  assert.deepEqual(f({ from: "2026-11-05", to: "2026-12-10" }), ids([c, b]));
  assert.deepEqual(f({ from: "2026-12-11", withoutFullLap: true }), ids([e, d]));
  assert.deepEqual(f({ trackId: 2, category: "race" }), []);
  assert.deepEqual(drives.circuitsOf(all), [
    { track_id: 2, track_name: "Azure Bay" },
    { track_id: 1, track_name: "North Ring" },
  ]);
});

test("the comparable key is circuit, session type and car type", () => {
  const one = drive("2026-01-01T00:00:00");
  const key = drives.comparableKey(one);
  assert.equal(drives.comparableKey({ ...one, assists_summary: "TC full" }), key);
  assert.notEqual(drives.comparableKey({ ...one, track_id: 9 }), key);
  assert.notEqual(drives.comparableKey({ ...one, session_type_name: "OSQ" }), key);
  assert.notEqual(drives.comparableKey({ ...one, formula: 8 }), key);
});

test("one fastest mark for each circuit, type and car type", () => {
  const slow = drive("2026-01-01T00:00:00", { best_lap_ms: 82000 });
  const fast = drive("2026-01-02T00:00:00", { best_lap_ms: 80000 });
  const otherCar = drive("2026-01-03T00:00:00", { best_lap_ms: 90000, formula: 8 });
  const otherType = drive("2026-01-04T00:00:00", { best_lap_ms: 95000, session_type_name: "OSQ" });
  const none = drive("2026-01-05T00:00:00", { best_lap_ms: null });
  const marks = drives.fastestDrives([none, otherType, otherCar, fast, slow]);
  assert.deepEqual([...marks].sort(), ids([fast, otherCar, otherType]).sort());
});

test("lines on Home join only the same type, assists and car type", () => {
  const a = drive("2026-01-01T00:00:00");
  const b = drive("2026-01-02T00:00:00");
  const assists = drive("2026-01-03T00:00:00", { assists_summary: "TC full" });
  const car = drive("2026-01-04T00:00:00", { formula: 8, car_type_name: "Car type 8" });
  const type = drive("2026-01-05T00:00:00", { session_type_name: "Time Trial" });
  const elsewhere = drive("2026-01-06T00:00:00", { track_id: 2 });
  const untimed = drive("2026-01-07T00:00:00", { best_lap_ms: null });
  const lines = drives.bestLapLines([untimed, elsewhere, type, car, assists, b, a], 1);
  assert.deepEqual(
    lines.map((l) => ids(l.drives)),
    [ids([a, b]), ids([assists]), ids([car]), ids([type])],
  );
  assert.equal(lines[2].car_type_name, "Car type 8");
  assert.equal(lines[1].assists_summary, "TC full");
  assert.equal(lines[3].session_type_name, "Time Trial");
});

test("new best laps of a month are compared only with earlier drives of the same key", () => {
  const first = drive("2026-11-01T10:00:00", { best_lap_ms: 81000 });
  const better = drive("2026-12-02T10:00:00", { best_lap_ms: 80500 });
  const worse = drive("2026-12-03T10:00:00", { best_lap_ms: 80900 });
  const equal = drive("2026-12-04T10:00:00", { best_lap_ms: 80500 });
  const best = drive("2026-12-05T10:00:00", { best_lap_ms: 80000 });
  const firstOfItsKind = drive("2026-12-06T10:00:00", { formula: 8, best_lap_ms: 70000 });
  const later = drive("2027-01-02T10:00:00", { best_lap_ms: 60000 });
  const all = [later, firstOfItsKind, best, equal, worse, better, first];
  assert.deepEqual([...drives.newBests(all, "2026-12")].sort(), ids([better, best]).sort());
  assert.deepEqual([...drives.newBests(all, "2026-11")], []);
});

test("a month: its drives and totals", () => {
  const { c, d, e, all } = library();
  assert.deepEqual(ids(drives.drivesOfMonth(all, "2026-12")), ids([e, d, c]));
  assert.deepEqual(drives.monthsWithDrives(all), ["2026-11", "2026-12"]);
  assert.deepEqual(drives.monthTotals(all, "2026-12"), {
    seconds: 1800,
    drives: 3,
    laps: 8,
    circuits: 2,
    days: 3,
  });
});

test("each game is kept apart", () => {
  const f1 = drive("2026-12-01T10:00:00");
  const ac = drive("2026-12-02T10:00:00", { game: "assetto_corsa" });
  assert.deepEqual(drives.gamesOf([ac, f1]), ["assetto_corsa", "f1_23"]);
  assert.deepEqual(ids(drives.drivesOfGame([ac, f1], "f1_23")), [f1.session_uid]);
  assert.notEqual(drives.comparableKey(ac), drives.comparableKey(f1));
});

test("a drive with unknown assists has a line of its own", () => {
  const more = { game: "assetto_corsa", assists_known: false, assists_summary: "assists not known" } as const;
  const two = [drive("2026-12-02T10:00:00", more), drive("2026-12-01T10:00:00", more)];
  assert.equal(drives.bestLapLines(two, 1).length, 2);
});

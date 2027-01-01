import assert from "node:assert/strict";
import { test } from "node:test";
import type { Drive, ExcursionRow, LapRow, TrackLapRow, ZonesResult } from "../src/api.ts";
import { offTrackWords } from "../src/pages/lap/choices.ts";
import {
  byLoss, changeIn, closeUp, defaultLap, direction, hasValues, inPart, isPart, lapsByDrive, minus, nameOf,
  NO_POINT, onlyValue, onTrack, partOf, referenceOf, viewOf, zoneRows,
} from "../src/pages/lap/choices.ts";

const row = (lap_number: number, counts: boolean, lap_time_ms: number | null = 90000) =>
  ({ lap_number, counts, lap_time_ms }) as LapRow;

test("the default lap leaves something to compare", () => {
  const laps = [row(1, false), row(2, true), row(3, true), row(4, false), row(5, false, null)];
  const all = new Set([1, 2, 3, 4]);
  assert.equal(defaultLap(laps, all, 2), 3, "the last counting lap");
  assert.equal(defaultLap(laps, all, 3), 2, "not the best one");
  assert.equal(defaultLap(laps.slice(2), all, 3), 4, "else the last full lap");
  assert.equal(defaultLap([row(3, true), row(4, true)], new Set([3]), 3), 3, "a lap without a trace isn't chosen");
  assert.equal(defaultLap([row(1, false, null)], new Set(), null), 1, "a drive without a full lap");
  assert.equal(defaultLap([], new Set(), null), null);
});

test("the address says which reference and view to show", () => {
  const best = { session_uid: "7", lap_number: 2 };
  assert.equal(referenceOf(undefined, best), best);
  assert.equal(referenceOf("best", best), best);
  assert.equal(referenceOf("rubbish", best), best);
  assert.equal(referenceOf("none", best), null);
  assert.deepEqual(referenceOf("9:4", best), { session_uid: "9", lap_number: 4 });
  assert.equal(viewOf({ view: "zones" }), "zones");
  assert.equal(viewOf({ view: "rubbish" }), "map");
});

test("the name of the reference", () => {
  const started_at = "2026-10-09T12:00:00Z";
  const drives = [
    { session_uid: "7", best_lap_number: 2, started_at },
    { session_uid: "9", best_lap_number: null, started_at },
  ] as Drive[];
  const lap = (session_uid: string, lap_number: number) => ({ session_uid, lap_number });
  assert.equal(nameOf(lap("7", 2), lap("7", 2), drives[0], drives).long, "your best lap");
  assert.equal(nameOf(lap("7", 5), lap("7", 2), drives[0], drives).short, "Lap 5");
  assert.equal(nameOf(lap("9", 4), lap("7", 2), drives[0], drives).long, "lap 4 of 9 October");
  assert.equal(nameOf(lap("9", 1), lap("9", 1), drives[1], drives).short, "Fastest lap");
});

test("a part of less than 64 m, or none, is the whole lap", () => {
  assert.deepEqual(partOf({}, 5400), [0, 5400]);
  assert.deepEqual(partOf({ from: "100", to: "148" }, 5400), [0, 5400]);
  assert.deepEqual(partOf({ from: "100", to: "164" }, 5400), [100, 164]);
  assert.deepEqual(partOf({ from: "x", to: "600" }, 5400), [0, 5400]);
  assert.deepEqual(partOf({ from: "5000", to: "9000" }, 5400), [5000, 5400], "from a longer circuit");
  assert.equal(isPart([0, 5400], 5400), false);
  assert.equal(isPart([0, 5300], 5400), true);
});

test("the change in a part uses the metres, and the nearest known one at its ends", () => {
  // Metre 3 has no row, and metre 5 no value.
  const metres = [0, 1, 2, 4, 5, 6];
  const values = [0, 10, 20, 40, null, 60];
  assert.equal(changeIn(metres, values, [1, 4]), 30);
  assert.equal(changeIn(metres, values, [3, 6]), 20, "from metre 4");
  assert.equal(changeIn(metres, values, [0, 9]), 60, "to the last known metre");
  assert.equal(changeIn(metres, values, [4, 5]), null, "only one known metre");
  assert.equal(changeIn(metres, values, [7, 90]), null, "after the end of an unfinished lap");
});

test("zones in the order of their loss, and those in a part", () => {
  const loss = [20, 300, null, -100];
  const zones = {
    zones: loss.map((_, i) => ({ number: i + 1, start_m: i * 1000, slowest_m: i * 1000 + 500, end_m: i * 1000 + 1000 })),
    laps: [{ lap_number: 6, counts: true, zones: loss.map((loss_ms, i) => ({ number: i + 1, loss_ms })) }],
  } as unknown as ZonesResult;
  const rows = zoneRows(zones, 6);
  assert.deepEqual(byLoss(rows).map((r) => r.number), [2, 1, 4, 3]);
  assert.deepEqual(inPart(rows, [500, 1600]).map((r) => r.number), [1, 2]);
  assert.equal(zoneRows(zones, 7)[0].mine, undefined, "an unfinished lap has no values");
  assert.deepEqual([29, -29, 30, -30, null].map(direction), [0, 0, 1, -1, 0]);
  assert.deepEqual(closeUp({ number: 1, start_m: 300, slowest_m: 500, end_m: 1000 }), [300, 770]);
});

test("a value that never changes, and one that isn't there", () => {
  assert.equal(onlyValue([[100, null, 100], [100]]), 100);
  assert.equal(onlyValue([[100, 100], [101]]), null);
  assert.equal(onlyValue([[null], undefined]), null);
  assert.equal(hasValues([[null, null], undefined]), false);
  assert.equal(hasValues([[null], [0]]), true);
});

test("a difference is by metre, not by row", () => {
  const a = { metres: [0, 1, 2, 3], values: [10, 20, 30, 40] };
  const b = { metres: [0, 2, 3], values: [1, 2, null] };
  assert.deepEqual(minus(a, b), [9, null, 28, null]);
});

test("laps to compare with: this drive first, then the newest, without drives that have no full lap", () => {
  const lap = (session_uid: string, day: number, lap_number: number, lap_time_ms: number | null) =>
    ({ session_uid, started_at: `2026-10-0${day}T10:00:00Z`, lap_number, lap_time_ms }) as TrackLapRow;
  const rows = [lap("1", 1, 2, 90), lap("3", 3, 1, 90), lap("1", 1, 1, 91), lap("2", 2, 1, null), lap("4", 4, 1, 90)];
  assert.deepEqual(
    lapsByDrive(rows, "1").map((laps) => laps.map((l) => `${l.session_uid}:${l.lap_number}`)),
    [["1:1", "1:2"], ["4:1"], ["3:1"]],
  );
});

test("where the car left the track, with and without the surface", () => {
  const place = (surface: string | null, wheels: string, start_m: number) =>
    ({ surface, wheels, start_m, length_m: 40.4 }) as ExcursionRow;
  assert.equal(
    offTrackWords([place(null, "fl,fr,rl,rr", 895), place(null, "fl,fr,rl,rr", 2702)]),
    "All four wheels left the track at 895 m, for 40 m; all four wheels left the track at 2702 m, for 40 m.",
  );
  assert.equal(
    offTrackWords([place("grass,gravel", "fl,rl", 10)]),
    "Wheels left the track at 10 m, for 40 m on grass and gravel.",
  );
});

test("a lap without a point on the track has a sentence instead of charts", () => {
  const lap = (speed_kph: (number | null)[]) => ({ channels: { speed_kph } });
  assert.equal(onTrack(lap([])), false);
  assert.equal(onTrack(lap([null, null, null])), false, "the car never moved");
  assert.equal(onTrack(lap([null, 120, 121])), true, "a lap with data keeps its charts");
  assert.equal(NO_POINT, "This lap has no point on the track, so it has no charts.");
});

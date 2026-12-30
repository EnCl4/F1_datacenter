import assert from "node:assert/strict";
import { test } from "node:test";
import type { DeletedDrive, Drive } from "../src/api.ts";
import { monthsWithDrives, monthTotals, newBests, notesLeft } from "../src/drives.ts";
import {
  calendarCells,
  circuitsOfDay,
  dayKey,
  entriesOfDay,
  monthsAround,
} from "../src/pages/month/calendar.ts";

test("a month starts on a Monday and ends a row of seven", () => {
  // 1 December 2026 is a Tuesday.
  const cells = calendarCells("2026-12");
  assert.deepEqual(cells.slice(0, 3), [null, 1, 2]);
  assert.equal(cells.length % 7, 0);
  assert.equal(cells.filter((d) => d !== null).length, 31);
  assert.equal(dayKey("2026-12", 9), "2026-12-09");
});

test("the drives of a day are grouped by circuit, in the order driven", () => {
  // No "Z": the computer's own time.
  const drive = (uid: string, track_id: number, started_at: string) =>
    ({ session_uid: uid, track_id, started_at }) as Drive;
  const newestFirst = [
    drive("d", 3, "2026-12-20T10:00:00"),
    drive("c", 3, "2026-12-19T23:00:00"),
    drive("b", 16, "2026-12-19T18:00:00"),
    drive("a", 3, "2026-12-19T09:00:00"),
  ];
  const found = circuitsOfDay(newestFirst, "2026-12-19");
  assert.deepEqual(
    found.map((list) => list.map((d) => d.session_uid)),
    [["a", "c"], ["b"]],
  );
});

test("earlier and later go to the nearest months with drives", () => {
  const months = ["2026-09", "2026-10", "2026-12"];
  assert.deepEqual(monthsAround(months, "2026-10"), { earlier: "2026-09", later: "2026-12" });
  assert.deepEqual(monthsAround(months, "2026-11"), { earlier: "2026-10", later: "2026-12" });
  assert.deepEqual(monthsAround(months, "2026-09"), { earlier: null, later: "2026-10" });
});

// --- the notes of deleted drives (feature 009) --------------------------------------------

/* No "Z": the computer's own time. */
const driven = (session_uid: string, track_id: number, started_at: string) =>
  ({
    session_uid,
    track_id,
    started_at,
    duration_s: 100,
    num_full_laps: 5,
    best_lap_ms: 90_000,
    session_type_name: "Race",
    formula: 0,
  }) as Drive;

const note = (session_uid: string, track_id: number, started_at: string) =>
  ({ session_uid, track_id, started_at, duration_s: 60, full_laps: 2 }) as DeletedDrive;

test("the totals of a month count the notes: time, drives, laps, circuits and days", () => {
  const drives = [driven("a", 3, "2026-12-19T09:00:00")];
  const notes = [
    note("x", 3, "2026-12-19T11:00:00"),
    note("y", 16, "2026-12-20T11:00:00"),
    note("z", 7, "2026-11-30T11:00:00"),
  ];
  assert.deepEqual(monthTotals(drives, "2026-12", notes), {
    seconds: 220,
    drives: 3,
    laps: 9,
    circuits: 2,
    days: 2,
  });
  assert.deepEqual(monthTotals(drives, "2026-12"), {
    seconds: 100,
    drives: 1,
    laps: 5,
    circuits: 1,
    days: 1,
  });
});

test("a month with only notes is a month with driving, also before the first drive", () => {
  const drives = [driven("a", 3, "2026-12-19T09:00:00")];
  const notes = [note("x", 16, "2026-09-05T11:00:00")];
  assert.deepEqual(monthsWithDrives(drives, notes), ["2026-09", "2026-12"]);
  assert.deepEqual(monthsWithDrives([], notes), ["2026-09"]);
  assert.deepEqual(monthTotals([], "2026-09", notes), {
    seconds: 60,
    drives: 1,
    laps: 2,
    circuits: 1,
    days: 1,
  });
});

test("a note is never a new best lap", () => {
  // Only drives are asked: a note holds no time.
  const drives = [
    driven("b", 3, "2026-12-20T09:00:00"),
    { ...driven("a", 3, "2026-12-19T09:00:00"), best_lap_ms: 95_000 },
  ];
  assert.deepEqual([...newBests(drives, "2026-12")], ["b"]);
});

test("a drive in the library hides its note, also one without a full lap", () => {
  const drives = [{ ...driven("a", 3, "2026-12-19T09:00:00"), num_full_laps: 0 }];
  const notes = [note("a", 3, "2026-12-19T09:00:00"), note("x", 3, "2026-12-19T11:00:00")];
  assert.deepEqual(
    notesLeft(notes, drives).map((n) => n.session_uid),
    ["x"],
  );
});

test("a day has its drives and its notes apart, in the order driven", () => {
  const drives = [
    driven("c", 3, "2026-12-19T15:00:00"),
    driven("a", 16, "2026-12-19T09:00:00"),
    driven("o", 3, "2026-12-18T09:00:00"),
  ];
  // Newest first, as the server sends them.
  const notes = [
    note("z", 3, "2026-12-19T16:00:00"),
    note("y", 3, "2026-12-19T10:00:00"),
  ];
  assert.deepEqual(
    entriesOfDay(drives, notes, "2026-12-19").map((e) => [e.gone, e.list.map((d) => d.session_uid)]),
    [
      [false, ["a"]],
      [true, ["y", "z"]],
      [false, ["c"]],
    ],
  );
  assert.deepEqual(entriesOfDay(drives, notes, "2026-12-01"), []);
});

test("a thousand notes are counted", () => {
  const notes = Array.from({ length: 1000 }, (_, i) =>
    note(String(i), i % 20, `2026-${String((i % 10) + 1).padStart(2, "0")}-05T10:00:00`),
  );
  assert.equal(monthsWithDrives([], notes).length, 10);
  assert.equal(monthTotals([], "2026-03", notes).drives, 100);
  assert.equal(entriesOfDay([], notes, "2026-03-05").flatMap((e) => e.list).length, 100);
});

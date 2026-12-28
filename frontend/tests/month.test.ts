import assert from "node:assert/strict";
import { test } from "node:test";
import type { Drive } from "../src/calls.ts";
import { calendarCells, circuitsOfDay, dayKey, monthsAround } from "../src/pages/month/calendar.ts";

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

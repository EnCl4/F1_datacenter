/** The days of one month and the drives in them. No JSX: `npm test` loads this file. */
import type { DeletedDrive, Drive } from "../../api.ts";
import { localDay } from "../../format.ts";

/** The month's days in rows of 7, Monday first; `null` outside the month. */
export function calendarCells(month: string): (number | null)[] {
  const [year, m] = month.split("-").map(Number);
  const before = (new Date(year, m - 1, 1).getDay() + 6) % 7;
  const days = new Date(year, m, 0).getDate();
  const cells: (number | null)[] = Array(before).fill(null);
  for (let day = 1; day <= days; day++) cells.push(day);
  while (cells.length % 7) cells.push(null);
  return cells;
}

export const dayKey = (month: string, day: number) => `${month}-${String(day).padStart(2, "0")}`;

/** The drives of one day by circuit: circuits and drives both in the order driven. */
export function circuitsOfDay<T extends { track_id: number; started_at: string }>(
  drives: readonly T[],
  day: string,
): T[][] {
  const circuits = new Map<number, T[]>();
  // The list is newest first.
  for (const d of [...drives].reverse()) {
    if (localDay(d.started_at) !== day) continue;
    const found = circuits.get(d.track_id);
    if (found) found.push(d);
    else circuits.set(d.track_id, [d]);
  }
  return [...circuits.values()];
}

/** One button of a day: the drives at a circuit, or the notes of deleted ones there. */
export type DayEntry =
  | { gone: false; list: Drive[] }
  | { gone: true; list: DeletedDrive[] };

/** The buttons of one day, in the order driven. */
export function entriesOfDay(
  drives: readonly Drive[],
  notes: readonly DeletedDrive[],
  day: string,
): DayEntry[] {
  const entries: DayEntry[] = [
    ...circuitsOfDay(drives, day).map((list) => ({ gone: false as const, list })),
    ...circuitsOfDay(notes, day).map((list) => ({ gone: true as const, list })),
  ];
  const start = (e: DayEntry) => Date.parse(e.list[0].started_at);
  return entries.sort((a, b) => start(a) - start(b));
}

/** The nearest months with drives before and after this one. `months` is oldest first. */
export const monthsAround = (months: readonly string[], month: string) => ({
  earlier: months.filter((m) => m < month).pop() ?? null,
  later: months.find((m) => m > month) ?? null,
});

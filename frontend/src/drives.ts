/**
 * What the pages work out from the list of drives (design 5.2).
 *
 * Every function takes the list as the server sends it, newest first. No JSX here:
 * `npm test` loads this file.
 */
import type { DeletedDrive, Drive, Game } from "./api.ts";
import { localDay, localMonth } from "./format.ts";

/** A drive with at least one lap that has a lap time (glossary: full lap). */
export function hasFullLap(drive: Drive): boolean {
  return drive.num_full_laps > 0;
}

export const newestWithFullLap = (drives: readonly Drive[]): Drive | null =>
  drives.find(hasFullLap) ?? null;

/** The drive Home starts with (R3.1). */
export const newestWithCountingLap = (drives: readonly Drive[]): Drive | null =>
  drives.find((d) => d.num_counting_laps > 0) ?? null;

/** The drive with this uid; else the newest with a full lap; else the newest. */
export function chosenDrive(drives: readonly Drive[], uid: string | null): Drive | null {
  return (
    drives.find((d) => d.session_uid === uid) ?? newestWithFullLap(drives) ?? drives[0] ?? null
  );
}

const indexOf = (drives: readonly Drive[], drive: Drive) =>
  drives.findIndex((d) => d.session_uid === drive.session_uid);

/** The next older drive with a full lap (R2.6). */
export function earlierDrive(drives: readonly Drive[], drive: Drive): Drive | null {
  const i = indexOf(drives, drive);
  return i < 0 ? null : newestWithFullLap(drives.slice(i + 1));
}

/** The next newer drive with a full lap (R2.6). */
export function laterDrive(drives: readonly Drive[], drive: Drive): Drive | null {
  const i = indexOf(drives, drive);
  return i < 0 ? null : (drives.slice(0, i).reverse().find(hasFullLap) ?? null);
}

// --- the list of drives ---------------------------------------------------------------

export type Category = "race" | "qualifying" | "practice" | "time_trial";

export interface DriveFilter {
  trackId: number | null;
  /** "" for every type. */
  category: Category | "";
  /** Days as "2026-12-09", both included; "" for no limit. */
  from: string;
  to: string;
  /** Show drives without a full lap too (R2.4). */
  withoutFullLap: boolean;
}

export const NO_FILTER: DriveFilter = {
  trackId: null,
  category: "",
  from: "",
  to: "",
  withoutFullLap: false,
};

export function filterDrives(drives: readonly Drive[], filter: DriveFilter): Drive[] {
  const { trackId, category, from, to, withoutFullLap } = filter;
  return drives.filter((d) => {
    if (!withoutFullLap && !hasFullLap(d)) return false;
    if (trackId !== null && d.track_id !== trackId) return false;
    if (category && d.session_category !== category) return false;
    if (!from && !to) return true;
    const day = localDay(d.started_at);
    return (!from || day >= from) && (!to || day <= to);
  });
}

/** Each circuit once, by name. */
export function circuitsOf(drives: readonly Drive[]): { track_id: number; track_name: string }[] {
  const names = new Map(drives.map((d) => [d.track_id, d.track_name]));
  return [...names]
    .map(([track_id, track_name]) => ({ track_id, track_name }))
    .sort((a, b) => a.track_name.localeCompare(b.track_name));
}

// --- games ----------------------------------------------------------------------------

/** The games of the drives, the one of the newest drive first. */
export const gamesOf = (drives: readonly Drive[]): Game[] => [
  ...new Set(drives.map((d) => d.game ?? "f1_23")),
];

export const drivesOfGame = (drives: readonly Drive[], game: Game): Drive[] =>
  drives.filter((d) => (d.game ?? "f1_23") === game);

// --- comparing ------------------------------------------------------------------------

/**
 * Lap times of two drives can stand side by side when this is the same (design 5.2).
 * The circuit's and the car's number are a game's own, so laps of two games never meet.
 */
export const comparableKey = (d: Drive): string =>
  `${d.game ?? "f1_23"}|${d.track_id}|${d.session_type_name}|${d.formula}`;

const timed = (d: Drive): d is Drive & { best_lap_ms: number } => d.best_lap_ms !== null;

/** The uids of the fastest drive of each circuit, type and car type (R2.7). */
export function fastestDrives(drives: readonly Drive[]): Set<string> {
  const best = new Map<string, number>();
  for (const d of drives.filter(timed)) {
    const key = comparableKey(d);
    best.set(key, Math.min(best.get(key) ?? Infinity, d.best_lap_ms));
  }
  return new Set(
    drives
      .filter((d) => d.best_lap_ms !== null && d.best_lap_ms === best.get(comparableKey(d)))
      .map((d) => d.session_uid),
  );
}

/** Drives that Home joins with one line: same type, assists and car type (R3.4). */
export interface BestLapLine {
  key: string;
  session_type_name: string;
  formula: number;
  car_type_name: string;
  assists_summary: string;
  /** Oldest first; each has a `best_lap_ms`. */
  drives: Drive[];
}

/** The lines of one circuit, the one that was started first at the top. */
export function bestLapLines(drives: readonly Drive[], trackId: number): BestLapLine[] {
  const lines = new Map<string, BestLapLine>();
  for (const d of [...drives].reverse()) {
    if (d.track_id !== trackId || d.best_lap_ms === null) continue;
    // Assists that aren't known may differ from any other drive's, so its line stays alone.
    const assists = d.assists_known === false ? d.session_uid : d.assists_summary;
    const key = `${comparableKey(d)}|${assists}`;
    let line = lines.get(key);
    if (!line) {
      const { session_type_name, formula, car_type_name, assists_summary } = d;
      line = { key, session_type_name, formula, car_type_name, assists_summary, drives: [] };
      lines.set(key, line);
    }
    line.drives.push(d);
  }
  return [...lines.values()];
}

// --- months ---------------------------------------------------------------------------

/*
 * The month counts the notes of deleted drives too (feature 009, R7.5): it shows what was
 * driven, and not what was kept. `newBests` doesn't get them: a note has no lap time.
 */

export const drivesOfMonth = <T extends { started_at: string }>(
  drives: readonly T[],
  month: string,
): T[] => drives.filter((d) => localMonth(d.started_at) === month);

/** The notes to show: a drive that is in the library is shown as a drive (R7.9). */
export function notesLeft(
  notes: readonly DeletedDrive[],
  drives: readonly Drive[],
): DeletedDrive[] {
  const there = new Set(drives.map((d) => d.session_uid));
  return notes.filter((n) => !there.has(n.session_uid));
}

/** Months that hold a drive or a note, oldest first. */
export const monthsWithDrives = (
  drives: readonly Drive[],
  notes: readonly DeletedDrive[] = [],
): string[] => [...new Set([...drives, ...notes].map((d) => localMonth(d.started_at)))].sort();

/**
 * The uids of the drives of a month that set a new best lap: faster than every earlier
 * drive with the same key (R9.2). The first drive of a key has nothing to beat.
 */
export function newBests(drives: readonly Drive[], month: string): Set<string> {
  const best = new Map<string, number>();
  const found = new Set<string>();
  for (const d of [...drives].reverse()) {
    if (!timed(d)) continue;
    const key = comparableKey(d);
    const before = best.get(key);
    if (before !== undefined && d.best_lap_ms < before && localMonth(d.started_at) === month) {
      found.add(d.session_uid);
    }
    best.set(key, Math.min(before ?? Infinity, d.best_lap_ms));
  }
  return found;
}

export function monthTotals(
  drives: readonly Drive[],
  month: string,
  notes: readonly DeletedDrive[] = [],
) {
  const kept = drivesOfMonth(drives, month);
  const gone = drivesOfMonth(notes, month);
  const all = [...kept, ...gone];
  return {
    seconds: all.reduce((sum, d) => sum + d.duration_s, 0),
    drives: all.length,
    /** Full laps. */
    laps:
      kept.reduce((sum, d) => sum + d.num_full_laps, 0) +
      gone.reduce((sum, n) => sum + n.full_laps, 0),
    circuits: new Set(all.map((d) => d.track_id)).size,
    days: new Set(all.map((d) => localDay(d.started_at))).size,
  };
}

/**
 * What the Lap page shows, worked out from the address and the server's answers. No JSX
 * here: `npm test` loads this file.
 */
import type {
  Drive,
  ExcursionRow,
  LapKey,
  LapRow,
  TrackLapRow,
  Zone,
  ZoneLapValues,
  ZonesResult,
} from "../../api.ts";
import type { Params } from "../../address.ts";
import { parseLapRef } from "../../address.ts";
import { dayMonth, dayShort, EQUAL_BELOW_MS, metres } from "../../format.ts";
import { byMetre, SHORTEST_PART, type Range, type Values } from "../../draw/scale.ts";

export type View = "map" | "zones" | "replay";

export const viewOf = (params: Params): View =>
  params.view === "zones" || params.view === "replay" ? params.view : "map";

export const sameLap = (a: LapKey | null, b: LapKey | null): boolean =>
  !!a && !!b && a.session_uid === b.session_uid && a.lap_number === b.lap_number;

/**
 * The lap to show when the address names none that exists: the last counting lap that isn't
 * the best one, so that there is something to compare; else the last full lap; else the
 * best lap; else the last lap there is. `traced` are the full laps with a trace.
 */
export function defaultLap(
  laps: readonly LapRow[],
  traced: ReadonlySet<number>,
  best: number | null,
): number | null {
  const others = laps.filter((l) => traced.has(l.lap_number) && l.lap_number !== best);
  const found = others.filter((l) => l.counts).at(-1) ?? others.at(-1);
  return found?.lap_number ?? best ?? laps.at(-1)?.lap_number ?? null;
}

/** The reference that `against` names, whether or not it is the chosen lap itself. */
export const referenceOf = (against: string | undefined, best: LapKey | null): LapKey | null =>
  against === "none" ? null : (parseLapRef(against) ?? best);

export interface Name {
  /** Above a chart or a column: "Best lap". */
  short: string;
  /** In a sentence: "your best lap". */
  long: string;
}

/** What the reference is called. `best` is the drive's own reference, which may not count. */
export function nameOf(reference: LapKey, best: LapKey | null, drive: Drive, drives: readonly Drive[]): Name {
  if (sameLap(reference, best)) {
    return drive.best_lap_number === null
      ? { short: "Fastest lap", long: "your fastest lap" }
      : { short: "Best lap", long: "your best lap" };
  }
  const { session_uid, lap_number } = reference;
  const other = drives.find((d) => d.session_uid === session_uid);
  if (session_uid === drive.session_uid || !other) {
    return { short: `Lap ${lap_number}`, long: `lap ${lap_number}` };
  }
  return {
    short: `Lap ${lap_number}, ${dayShort(other.started_at)}`,
    long: `lap ${lap_number} of ${dayMonth(other.started_at)}`,
  };
}

/** The selected part in the address, or the whole lap when there is none that makes sense. */
export function partOf(params: Params, last: number): Range {
  const [from, to] = [params.from, params.to].map((text) => Math.round(Number(text ?? NaN)));
  const part: Range = [Math.max(0, from), Math.min(last, to)];
  return part[1] - part[0] >= SHORTEST_PART ? part : [0, last];
}

export const isPart = ([from, to]: Range, last: number): boolean => from > 0 || to < last;

/**
 * How much a value that runs along the lap (the time, or the difference) changed in a part.
 * An end without a value uses the nearest known metre inside the part. `null` when no two
 * metres are known.
 */
export function changeIn(metres: Values, values: Values, [from, to]: Range): number | null {
  const line = byMetre(metres, values);
  let a = Math.max(0, Math.round(from));
  let b = Math.min(line.length - 1, Math.round(to));
  while (a < b && Number.isNaN(line[a])) a++;
  while (b > a && Number.isNaN(line[b])) b--;
  return a < b ? line[b] - line[a] : null;
}

/** The value of a lap in one zone, `undefined` for a lap without zone values. */
export type ZoneRow = Zone & { mine: ZoneLapValues | undefined };

export function zoneRows(zones: ZonesResult, lap: number): ZoneRow[] {
  const mine = zones.laps.find((l) => l.lap_number === lap)?.zones;
  return zones.zones.map((zone) => ({ ...zone, mine: mine?.find((v) => v.number === zone.number) }));
}

/** The largest loss first, the largest gain last, and what isn't known after that. */
export function byLoss(rows: readonly ZoneRow[]): ZoneRow[] {
  const loss = (row: ZoneRow) => row.mine?.loss_ms ?? -Infinity;
  return [...rows].sort((a, b) => (loss(a) === loss(b) ? a.number - b.number : loss(b) - loss(a)));
}

export const inPart = (rows: readonly ZoneRow[], [from, to]: Range): ZoneRow[] =>
  rows.filter((row) => row.slowest_m >= from && row.slowest_m <= to);

/** 1 for time lost, -1 for time gained, 0 for equal (R6.5) or not known. */
export const direction = (ms: number | null | undefined): -1 | 0 | 1 =>
  ms == null || Math.abs(ms) < EQUAL_BELOW_MS ? 0 : ms > 0 ? 1 : -1;

/** The part of a zone that is worth a close look: the braking and the way out. */
export const closeUp = (zone: Zone): Range => [
  Math.max(zone.start_m, zone.slowest_m - 350),
  Math.min(zone.end_m, zone.slowest_m + 270),
];

/** The one value that all these columns always have, or `null` when they change or are empty. */
export function onlyValue(columns: readonly (Values | undefined)[]): number | null {
  let only: number | null = null;
  for (const column of columns) {
    for (const value of column ?? []) {
      if (value == null) continue;
      if (only !== null && value !== only) return null;
      only = value;
    }
  }
  return only;
}

export const hasValues = (columns: readonly (Values | undefined)[]): boolean =>
  columns.some((column) => column?.some((value) => value != null));

/** Difference of two values, metre by metre. A metre that one of them lacks is a gap. */
export function minus(
  a: { metres: Values; values: Values },
  b: { metres: Values; values: Values },
): (number | null)[] {
  const other = byMetre(b.metres, b.values);
  return a.metres.map((metre, row) => {
    const mine = a.values[row];
    const its = metre == null ? undefined : other[Math.round(metre)];
    return mine == null || its === undefined || Number.isNaN(its) ? null : mine - its;
  });
}

/** The laps of `/laps?track_id=` by drive: this drive first, then the newest. */
export function lapsByDrive(rows: readonly TrackLapRow[], uid: string): TrackLapRow[][] {
  const drives = new Map<string, TrackLapRow[]>();
  for (const row of rows) {
    const laps = drives.get(row.session_uid);
    if (laps) laps.push(row);
    else drives.set(row.session_uid, [row]);
  }
  return [...drives.values()]
    .filter((laps) => laps.some((l) => l.lap_time_ms !== null))
    .map((laps) => laps.sort((a, b) => a.lap_number - b.lap_number))
    .sort(([a], [b]) => {
      if ((a.session_uid === uid) !== (b.session_uid === uid)) return a.session_uid === uid ? -1 : 1;
      return Date.parse(b.started_at) - Date.parse(a.started_at);
    });
}

/**
 * Where the car left the track, in one sentence. A game that doesn't say on what gives a
 * place only with all four wheels off.
 */
export function offTrackWords(places: readonly ExcursionRow[]): string {
  const told = places.map((p, i) => {
    const count = p.wheels.split(",").length;
    const who = count === 4 && p.surface === null ? "All four wheels" : count > 1 ? "Wheels" : "A wheel";
    const where = p.surface === null ? "" : ` on ${p.surface.replace(/,/g, " and ")}`;
    const start = i ? who.charAt(0).toLowerCase() + who.slice(1) : who;
    return `${start} left the track at ${metres(p.start_m)}, for ${metres(Math.max(1, p.length_m))}${where}`;
  });
  return `${told.join("; ")}.`;
}

export const NO_POINT = "This lap has no point on the track, so it has no charts.";

/**
 * `false` for a lap without a point on the track, as when the car never moved: its trace is
 * empty or has no values, so there is nothing to draw (feature 013, R7.1).
 */
export const onTrack = (trace: { channels: { speed_kph: readonly (number | null)[] } }): boolean =>
  trace.channels.speed_kph.filter((v) => v !== null).length > 1;

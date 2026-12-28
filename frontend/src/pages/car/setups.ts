/**
 * The setups of the library, named and grouped for the setup view (design 4.4).
 * No JSX: `npm test` loads this file.
 */
import type { Drive, SetupRun } from "../../calls.ts";
import * as format from "../../format.ts";
import { list } from "./values.ts";

export interface NamedSetup {
  id: string;
  /** "A", "B", … */
  letter: string;
  /** "Setup A" */
  name: string;
  values: Record<string, number>;
  /** The drives that used it on one lap or more, newest first. */
  drives: Drive[];
}

/**
 * Every setup once. As in the prototype, the one used in most drives is A; of two used
 * equally often, the one driven first.
 */
export function nameSetups(runs: readonly SetupRun[], drives: readonly Drive[]): NamedSetup[] {
  const found = new Map<string, { values: Record<string, number>; uids: Set<string> }>();
  for (const run of runs) {
    let setup = found.get(run.setup_id);
    if (!setup) found.set(run.setup_id, (setup = { values: run.values, uids: new Set() }));
    setup.uids.add(run.session_uid);
  }
  return [...found]
    .map(([id, { values, uids }]) => ({
      id,
      values,
      drives: drives.filter((d) => uids.has(d.session_uid)),
    }))
    .filter((setup) => setup.drives.length > 0)
    .map((setup) => ({
      ...setup,
      first: setup.drives.reduce((a, d) => (d.started_at < a ? d.started_at : a), "9999"),
    }))
    .sort(
      (a, b) =>
        b.drives.length - a.drives.length ||
        a.first.localeCompare(b.first) ||
        a.id.localeCompare(b.id),
    )
    .map(({ id, values, drives: used }, i) => {
      const letter = i < 26 ? String.fromCharCode(65 + i) : String(i + 1);
      return { id, values, drives: used, letter, name: `Setup ${letter}` };
    });
}

const holds = (run: SetupRun, lap: number) => lap >= run.from_lap && lap <= run.to_lap;

/** The setup of a drive: the one of its best lap, or of its last lap if it has none. */
export function setupOfDrive(runs: readonly SetupRun[], drive: Drive): string | null {
  const mine = runs.filter((r) => r.session_uid === drive.session_uid);
  const best = drive.best_lap_number;
  const ofBest = best === null ? undefined : mine.find((r) => holds(r, best));
  const last = mine.reduce<SetupRun | undefined>(
    (a, r) => (!a || r.to_lap > a.to_lap ? r : a),
    undefined,
  );
  return (ofBest ?? last)?.setup_id ?? null;
}

/** "lap 5", "laps 1 to 17", "laps 1 to 5 and 9 to 12". */
export function lapsText(runs: readonly { from_lap: number; to_lap: number }[]): string {
  const sorted = [...runs].sort((a, b) => a.from_lap - b.from_lap);
  const parts = sorted.map((r) =>
    r.from_lap === r.to_lap ? `${r.from_lap}` : `${r.from_lap} to ${r.to_lap}`,
  );
  const one = sorted.length === 1 && sorted[0].from_lap === sorted[0].to_lap;
  return `${one ? "lap" : "laps"} ${list(parts)}`;
}

/** The circuits of a setup's drives, each once. */
export const circuitsText = (setup: NamedSetup): string =>
  [...new Set(setup.drives.map((d) => d.track_name))].join(", ");

export interface DriveGroup {
  key: string;
  circuit: string;
  type: string;
  carType: string;
  drives: number;
  /** The fastest best lap that was driven with this setup. */
  bestMs: number | null;
}

/** The drives of a setup by circuit, type and car type. */
export function driveGroups(setup: NamedSetup, runs: readonly SetupRun[]): DriveGroup[] {
  const groups = new Map<string, DriveGroup>();
  for (const d of setup.drives) {
    const key = `${d.track_id}|${d.session_type_name}|${d.formula}`;
    let group = groups.get(key);
    if (!group) {
      group = {
        key,
        circuit: d.track_name,
        type: format.sessionType(d.session_type_name),
        carType: d.car_type_name,
        drives: 0,
        bestMs: null,
      };
      groups.set(key, group);
    }
    group.drives += 1;
    // A best lap made with another setup of the same drive isn't this setup's.
    const best = d.best_lap_number;
    const own =
      best !== null &&
      runs.some((r) => r.session_uid === d.session_uid && r.setup_id === setup.id && holds(r, best));
    if (own && d.best_lap_ms !== null) {
      group.bestMs = Math.min(group.bestMs ?? Infinity, d.best_lap_ms);
    }
  }
  return [...groups.values()];
}

/** The settings in their groups: field, name and decimals. `fuel_load` is no setting. */
export const SETTINGS: readonly (readonly [string, readonly (readonly [string, string, number])[]])[] =
  [
    [
      "Aerodynamics",
      [
        ["front_wing", "Front wing", 0],
        ["rear_wing", "Rear wing", 0],
      ],
    ],
    [
      "Differential",
      [
        ["on_throttle", "On throttle, %", 0],
        ["off_throttle", "Off throttle, %", 0],
      ],
    ],
    [
      "Suspension geometry",
      [
        ["front_camber", "Front camber, °", 1],
        ["rear_camber", "Rear camber, °", 1],
        ["front_toe", "Front toe, °", 2],
        ["rear_toe", "Rear toe, °", 2],
      ],
    ],
    [
      "Suspension",
      [
        ["front_suspension", "Front suspension", 0],
        ["rear_suspension", "Rear suspension", 0],
        ["front_anti_roll_bar", "Front anti-roll bar", 0],
        ["rear_anti_roll_bar", "Rear anti-roll bar", 0],
        ["front_suspension_height", "Front ride height", 0],
        ["rear_suspension_height", "Rear ride height", 0],
      ],
    ],
    [
      "Brakes",
      [
        ["brake_pressure", "Brake pressure, %", 0],
        ["brake_bias", "Brake bias, %", 0],
      ],
    ],
    [
      "Tyre pressure, psi",
      [
        ["front_left_tyre_pressure", "Front left", 1],
        ["front_right_tyre_pressure", "Front right", 1],
        ["rear_left_tyre_pressure", "Rear left", 1],
        ["rear_right_tyre_pressure", "Rear right", 1],
      ],
    ],
    ["Weight", [["ballast", "Ballast", 0]]],
  ];

export const SETTING_FIELDS: readonly string[] = SETTINGS.flatMap(([, rows]) => rows.map(([f]) => f));

/** The settings that aren't the same in two setups. */
export const differences = (a: NamedSetup, b: NamedSetup): Set<string> =>
  new Set(SETTING_FIELDS.filter((field) => a.values[field] !== b.values[field]));

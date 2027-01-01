/** A made-up drive of Assetto Corsa for the tests, as the messages send it. */
import { AC_NOTHING, normalizeAc, type AcKindOfMessage, type AcState } from "../src/live/ac.ts";

export const STATE = { state: "live" as const, silent_s: null, reading: false, problem: null, port: null };

export const DRIVE = {
  uid: "123", game: "assetto_corsa", kind: "race", track: "Test circuit", car: "Test car GT",
  length_m: 4000, laps_total: 8, shape: [[0, 0], [1000, 0], [1000, 1000], [0, 1000]], shape_from: "game",
  shape_closed: true,
  corners: [{ name: "First turn", from_m: 400, to_m: 620 }, { name: "Main straight", from_m: 3920, to_m: 40 }],
  addon: "missing",
};
export const FAST = {
  t: 312.45, lap: 4, lap_ms: 41230, dist: 1620.4, x: 12.3, z: -6.8, delta_ms: -180, expect_ms: 91820,
  counts: true, why_not: null, pit: 0, sector: 1, sectors: [30120, null, null], brake: 25, pos: 3,
  paused: false,
};
const TYRE = { in_c: 91, mid_c: 88.2, out_c: 95.1, core_c: 84, psi: 26.1, wear: 1.5 };
export const CAR = {
  tyres: [TYRE, TYRE, TYRE, TYRE], tyre: "Slick Medium (M)", tyre_age: 3, fuel_l: 22.4, fuel_laps: 7.47,
  fuel_spare: 2.06, fuel_off: false, bias: 58.5, damage: [0, 1.5, 0, 0, 0], air_c: 24, track_c: 31.5,
  grip: 98,
};
export const RACE = {
  place: 3, place_at: "line", start_place: 7, finished: false,
  reference: { ms: 92000, from: "lap 2 of this drive", sectors: [30100, 31000, 30900], differs: ["tyre age: 1 lap, now 3 laps"] },
};
export const LAPS = [
  { lap: 2, ms: 92000, sectors: [30100, 31000, 30900], counts: true, why_not: null, tyre: "Slick Medium (M)", age: 1, pos: 3, stop_s: null },
];

const wheel = (lap: number, best: number | null, diff: number | null) => ({ lap, best, diff });
export const COACH_TYRE = {
  laps: 5, psi: wheel(26.5, 26.2, 0.3), in_c: wheel(90, 88, 2), mid_c: wheel(88, 85, 3), out_c: wheel(80, 79, 1),
};
export const ZONE = { zone: 4, name: "Esses 2", at_m: 1488, from_m: 1210, to_m: 1702, loss_ms: 140, brake_m: -9, slowest_kph: -5, throttle_m: 12 };
export const COACH = {
  lap: 3, reference: "lap 2 of this drive", differs: ["tyre age: 1 lap, now 2 laps"], why_none: null, zones: 11,
  lost: [ZONE, { ...ZONE, zone: 9, name: null, at_m: 3920, from_m: 3600, to_m: 100, loss_ms: 60, brake_m: null, slowest_kph: null, throttle_m: null }],
  best: { ...ZONE, zone: 2, name: "Hairpin", at_m: 700, loss_ms: -80, brake_m: 6 },
  pace_s: 0.12, pace_laps: 6, tyre: "Slick Medium (M)", tyres: [COACH_TYRE, COACH_TYRE, COACH_TYRE, COACH_TYRE],
};

export const message = <K extends AcKindOfMessage>(kind: K, raw: unknown) => normalizeAc(kind, raw)!;

export interface Change {
  drive?: object;
  fast?: object | null;
  car?: object | null;
  race?: object | null;
  laps?: object[];
  coach?: object | null;
}

/** All the messages of one moment, with some fields changed. */
export function ac(c: Change = {}): AcState {
  return {
    ...AC_NOTHING,
    drive: message("drive", { ...DRIVE, ...c.drive }),
    fast: c.fast === null ? null : message("fast", { ...FAST, ...c.fast }),
    car: c.car === null ? null : message("car", { ...CAR, ...c.car }),
    race: c.race === null ? null : message("race", { ...RACE, ...c.race }),
    laps: message("laps", c.laps ?? LAPS),
    coach: c.coach === undefined || c.coach === null ? null : message("coach", { ...COACH, ...c.coach }),
  };
}

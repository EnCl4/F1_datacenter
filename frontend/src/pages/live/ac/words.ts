/**
 * The sentences of the live page of Assetto Corsa, and the few things it works out to write
 * them. No JSX here: `npm test` loads this file.
 */
import { exclusion, lapTime, MISSING, number, plural, signed } from "../../../format.ts";
import type {
  AcCar,
  AcCoach,
  AcDrive,
  AcFast,
  AcLap,
  AcRace,
  AcZone,
} from "../../../live/ac.ts";
import { known } from "../../../live/types.ts";

const OWN = /^lap (\d+) of this drive$/;

/** "Assetto Corsa, Test circuit, race" and the car; what isn't known is left out. */
export function headerWords(drive: AcDrive | null): { where: string; car: string } {
  return {
    where: ["Assetto Corsa", drive?.track, drive?.kind].filter(Boolean).join(", "),
    car: drive?.car ?? "",
  };
}

export function differenceLabel(race: AcRace | null): string {
  if (!race?.reference) return "Difference";
  const from = race.reference.from;
  if (!from) return "Difference to the reference lap";
  return OWN.test(from) ? "Difference to your best lap" : `Difference to ${from}`;
}

/** Why there is no difference, "" when there is nothing to say. */
export function differenceNote(fast: AcFast | null, race: AcRace | null): string {
  if (race?.finished) return "The race is over";
  if (race && !race.reference) return "The difference comes after the first counting lap.";
  if ((fast?.pit ?? 0) > 0) return "No difference in the pits";
  return "";
}

/** "Best 2:00.900, lap 2". */
export function bestLine(race: AcRace | null): string {
  if (race?.finished) return "The race is over";
  const reference = race?.reference;
  if (!reference) return "No reference lap yet";
  const from = reference.from;
  const own = from ? OWN.exec(from) : null;
  const which = own ? `lap ${own[1]}` : from;
  return [`Best ${lapTime(reference.ms)}`, which].filter(Boolean).join(", ");
}

export function lapOfRace(drive: AcDrive | null, lap: number | null): string {
  if (!known(lap)) return MISSING;
  const total = drive?.kind === "race" && known(drive.laps_total) ? ` / ${drive.laps_total}` : "";
  return `${lap}${total}`;
}

const WHY_NOT: Record<string, string> = {
  first_lap: "first lap",
  off_track: "off the track",
  pit: "through the pits",
  incomplete: "not recorded in full",
};

const whyNot = (code: string | null): string =>
  code ? (WHY_NOT[code] ?? exclusion(code).toLowerCase()) : "";

export function countsWords(fast: AcFast | null): string {
  if (fast?.counts === true) return "This lap counts";
  if (fast?.counts !== false) return "";
  const why = whyNot(fast.why_not);
  return why ? `Doesn't count: ${why}` : "This lap doesn't count";
}

function fromStart(place: number, start: number): string {
  const change = start - place;
  if (!change) return "as at the start";
  return `${change > 0 ? "up" : "down"} ${Math.abs(change)} from the start`;
}

/** Under the place (decision 7: without the add-on it is the one at the line). */
export function placeNote(drive: AcDrive | null, race: AcRace | null): string {
  if (!drive?.kind) return "";
  if (drive.kind !== "race") return "Places in races only";
  if (!race) return "";
  const where = race.finished ? "At the finish" : race.place_at === "live" ? "" : "At the line";
  const change =
    known(race.place) && known(race.start_place) ? fromStart(race.place, race.start_place) : "";
  const both = [where, change].filter(Boolean).join(", ");
  return both.charAt(0).toUpperCase() + both.slice(1);
}

/** Under the fuel in laps (R3.4). */
export function fuelNote(car: AcCar | null, race: AcRace | null): string {
  if (race?.finished) return "The race is over";
  if (!car) return "";
  if (car.fuel_off === true) return "Fuel use is switched off";
  if (!known(car.fuel_laps)) return "After a full lap";
  const spare = car.fuel_spare;
  if (!known(spare)) return "";
  if (Math.abs(spare) < 0.05) return "Forecast: just enough";
  return `Forecast: ${number(Math.abs(spare), 1)} laps ${spare > 0 ? "to spare" : "missing"}`;
}

export interface SectorRow {
  n: number;
  ms: number | null;
  /** The same sector of the reference lap, when it is known. */
  ref_ms: number | null;
  diff_ms: number | null;
  /** The one being driven. */
  now: boolean;
}

/** The sectors of this lap, against those of the reference lap. `ref`: what to call it. */
export function sectorRows(
  fast: AcFast | null,
  race: AcRace | null,
): { ref: string | null; rows: SectorRow[] } {
  const own = OWN.exec(race?.reference?.from ?? "");
  const rows = (fast?.sectors ?? []).map((ms, i) => {
    const ref_ms = race?.reference?.sectors?.[i] ?? null;
    return {
      n: i + 1,
      ms,
      ref_ms,
      diff_ms: known(ms) && known(ref_ms) ? ms - ref_ms : null,
      now: fast!.sector === i,
    };
  });
  const name = own ? `Lap ${own[1]}` : "Reference";
  return { ref: rows.some((r) => r.ref_ms !== null) ? name : null, rows };
}

/** "Reference: lap 2 of this drive, 2:00.900" */
export function referenceLine(race: AcRace | null): string {
  if (race?.finished) return "";
  const reference = race?.reference;
  if (!reference) return race ? "No reference lap yet" : "";
  const what = [reference.from, known(reference.ms) ? lapTime(reference.ms) : null].filter(Boolean);
  return what.length ? `Reference: ${what.join(", ")}` : "Reference lap not known";
}

/** What differs from the reference lap, at most so many lines of it. */
export function differsLines(differs: readonly string[] | null | undefined, most = 4): string[] {
  if (!differs) return [];
  if (!differs.length) return ["Nothing differs in its conditions"];
  const lines = differs.map((d) => d.charAt(0).toUpperCase() + d.slice(1));
  if (lines.length <= most) return lines;
  const left = lines.length - (most - 1);
  const names = differs.slice(most - 1).map((d) => d.split(":")[0]);
  return [...lines.slice(0, most - 1), `And ${left} more: ${names.join(", ")}`];
}

export function tyreTitle(car: AcCar | null): string {
  const age = known(car?.tyre_age) ? plural(car.tyre_age, "lap") : null;
  return ["Tyres", car?.tyre, age].filter(Boolean).join(", ");
}

/** What stands beside a lap in the list: "best", why it doesn't count, a stop. */
export function acLapNote(lap: AcLap, best: boolean): string {
  const why = lap.counts === false ? whyNot(lap.why_not) || "doesn't count" : "";
  const stop = known(lap.stop_s) ? `stop ${number(lap.stop_s, 1)} s` : "";
  return [best ? "best" : why, stop].filter(Boolean).join(", ");
}

// --- the coach (step B2) --------------------------------------------------------------------

/** "Hairpin", or "Corner 4, at 1,488 m" where the game has no name. */
export function cornerLabel(corner: AcZone): string {
  return corner.name ?? `Corner ${corner.zone}, at ${corner.at_m.toLocaleString("en-US")} m`;
}

/** "+0.21 s" */
export const lossWords = (corner: AcZone): string => `${signed(corner.loss_ms / 1000, 2)} s`;

/** "Best corner: Hairpin" */
export function bestCornerLabel(corner: AcZone): string {
  const label = cornerLabel(corner);
  return `Best corner: ${corner.name ? label : label.replace("Corner", "corner")}`;
}

/** What was different in this corner, as sentences; what was the same is left out (R8.2). */
export function cornerSentences(corner: AcZone): string[] {
  const { brake_m, slowest_kph, throttle_m } = corner;
  const found: string[] = [];
  if (known(brake_m) && brake_m) {
    found.push(`You braked ${number(Math.abs(brake_m))} m ${brake_m > 0 ? "later" : "earlier"}.`);
  }
  if (known(slowest_kph) && slowest_kph) {
    found.push(`Lowest speed ${number(Math.abs(slowest_kph))} km/h ${slowest_kph > 0 ? "more" : "less"}.`);
  }
  if (known(throttle_m) && throttle_m) {
    found.push(`Full throttle ${number(Math.abs(throttle_m))} m ${throttle_m > 0 ? "later" : "earlier"}.`);
  }
  return found;
}

export const NO_DIFFERENCE = "No clear difference found in braking, lowest speed or throttle.";

/** The one sentence beside the corner while driving. */
export const firstSentence = (corner: AcZone): string =>
  cornerSentences(corner)[0]?.replace(/\.$/, "") ?? "No clear difference in braking, speed or throttle";

const WHY_NO_ADVICE: Record<string, string> = {
  no_reference: "there was no lap yet to compare it with",
  pit: "it went through the pits",
  off_track: "you went off the track",
  incomplete: "it isn't recorded in full",
  first_lap: "it is the first lap of a race, with a standing start",
};

export const coachTitle = (race: AcRace | null): string =>
  race?.finished ? "Your last lap" : "Work on this next lap";

/** Said instead of the corners; "" when there are corners to show. */
export function coachSentence(coach: AcCoach | null, race: AcRace | null): string {
  if (!coach) {
    return race?.finished
      ? "The race is over. No lap was compared."
      : "After your first full lap: the corners that cost you the most time.";
  }
  const lap = known(coach.lap) ? `lap ${coach.lap}` : "the last lap";
  if (coach.why_none) {
    const why = WHY_NO_ADVICE[coach.why_none];
    return why ? `No advice for ${lap}: ${why}.` : `No advice for ${lap}.`;
  }
  if (coach.lost.length) return "";
  return coach.best
    ? `No corner of ${lap} cost you clear time.`
    : `No clear difference in time in any corner of ${lap}.`;
}

/** Which laps were compared, and what wasn't the same; nothing without a comparison. */
export function comparedLines(coach: AcCoach | null): string[] {
  if (!coach || coach.why_none || !coach.reference) return [];
  const lap = known(coach.lap) ? `Lap ${coach.lap}` : "The last lap";
  return [`${lap} against ${coach.reference}`, ...differsLines(coach.differs, 2)];
}

/** Below this change per lap, in seconds, the laps are as quick as each other. */
const STEADY_S = 0.03;

export function paceWords(coach: AcCoach | null): string {
  const pace = coach?.pace_s ?? null;
  if (!known(pace)) {
    const so_far = known(coach?.pace_laps) ? ` (${coach.pace_laps} so far)` : "";
    return `Pace comes after 4 counting laps${so_far}`;
  }
  if (Math.abs(pace) <= STEADY_S + 1e-9) return "Your laps are steady";
  return `${number(Math.abs(pace), 2)} s ${pace > 0 ? "slower" : "faster"} with each lap`;
}

/** The counting laps the pace is of: the newest ones up to the lap the coach spoke about. */
export function paceLaps(laps: readonly AcLap[] | null, coach: AcCoach | null): AcLap[] {
  const many = coach?.pace_laps ?? 0;
  if (!known(coach?.pace_s) || !many) return [];
  const until = coach.lap ?? Infinity;
  return (laps ?? []).filter((l) => l.counts === true && known(l.ms) && l.lap <= until).slice(-many);
}

/** The last lap's average pressure and its difference to the best laps, for one tyre. */
export function pressureLine(coach: AcCoach | null, wheel: number): string {
  const psi = coach?.tyres?.[wheel]?.psi;
  if (!psi || !known(psi.lap)) return "";
  const lap = known(coach!.lap) ? `Lap ${coach!.lap}` : "Last lap";
  const diff = known(psi.diff) ? `, ${signed(psi.diff, 1)} psi` : "";
  return `${lap}: ${number(psi.lap, 1)} psi${diff}`;
}

/** What the pressures of the last lap are compared with, or why they aren't. */
export function pressureNote(coach: AcCoach | null): string {
  if (!coach) return "Pressure against your own best laps comes after your first full lap.";
  if (!coach.tyres) {
    return "No lap average: the last lap touched the pits or isn't recorded in full.";
  }
  const best = Math.max(0, ...coach.tyres.map((t) => t.laps ?? 0));
  if (best < 3) return `Not enough best laps with this tyre yet to compare with: ${best} of 3.`;
  return "Lap average, against your own best laps here with this car and tyre.";
}

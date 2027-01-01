/**
 * What the Race page writes and draws from the server's answer (design 4.2): it chooses
 * and words the server's numbers. No JSX here: `npm test` loads this file.
 */
import type { Drive, LapRow, RaceCar, RaceEvent, RaceResult, StintRow, TyreSetRow } from "../../api.ts";
import type { LapRun } from "../../draw/LapChart.tsx";
import { celsius, lapTime, MISSING, ordinal, plural, seconds } from "../../format.ts";

/** A pace difference below this is "equally fast". */
const EQUAL_PACE_MS = 50;

const list = (laps: readonly number[]) =>
  laps.length < 2 ? laps.join("") : `${laps.slice(0, -1).join(", ")} and ${laps[laps.length - 1]}`;

/** Only for a race with a finished lap. */
export function headline(race: RaceResult): { title: string; sub: string } {
  const me = race.cars.find((car) => car.is_player)!;
  const of = race.cars.length;
  const { laps_recorded: laps, final_position: final, line_position: line } = race;
  const penalties = race.penalties_s ?? 0;
  const out = me.out_on_lap;
  const sub: string[] = [];
  let title: string;

  if (race.finished && final !== null) {
    title =
      out === null
        ? `You finished ${ordinal(final)} of ${of}.`
        : `You retired on lap ${out} and were classified ${ordinal(final)} of ${of}.`;
  } else if (out !== null) {
    title = `You retired on lap ${out}.`;
  } else if (me.place !== null) {
    title = `You were ${ordinal(me.place)} of ${of} after lap ${laps}.`;
  } else {
    title = `The recording ends after lap ${laps}.`;
  }

  const first = me.position[0];
  if (first !== undefined && first !== null) {
    const end = race.finished ? final : me.place;
    let text = first === end ? `You were also ${ordinal(first)} after lap 1` : `You were ${ordinal(first)} after lap 1`;
    const worst = Math.max(...me.position.filter((p): p is number => p !== null));
    if (worst > first && end !== null && worst > end) text += `, and as low as ${ordinal(worst)}`;
    sub.push(`${text}.`);
  }

  // A retired car has no place at the line worth telling.
  const crossed = race.finished && out === null && final !== null && line !== null;
  if (crossed && penalties > 0 && line < final) {
    sub.push(`You crossed the line ${ordinal(line)}; ${penalties} s of penalties made it ${ordinal(final)}.`);
  } else if (crossed && line !== final) {
    sub.push(`You crossed the line ${ordinal(line)}; the final result has you ${ordinal(final)}.`);
    if (penalties > 0) sub.push(`You had ${penalties} s of penalties.`);
  } else if (penalties > 0) {
    sub.push(`You had ${penalties} s of penalties.`);
  }

  const pits = race.pit_laps;
  if (!pits.length) sub.push("No pit stop.");
  else sub.push(`${plural(pits.length, "pit stop")}, after ${pits.length > 1 ? "laps" : "lap"} ${list(pits)}.`);
  if (!race.finished) sub.push(`The recording ends there; the race has ${race.total_laps} laps.`);
  return { title, sub: sub.join(" ") };
}

// --- a race of Assetto Corsa ----------------------------------------------------------
// Only your own car is recorded, so the page works from your laps (feature 012, R5.7).

export const OTHERS_NOT_RECORDED =
  "The other cars of Assetto Corsa aren't recorded, so there are no gaps and no lap times of theirs.";

/** The laps on which you went into your pit box, and how often. The game counts the times. */
const stopsOn = (laps: readonly LapRow[]) =>
  laps.flatMap((lap, i) => {
    const count = (lap.num_pit_stops ?? 0) - (laps[i - 1]?.num_pit_stops ?? 0);
    return count > 0 ? [{ lap, count }] : [];
  });

/** The lap on which a race was left: the unfinished one, else the one after the last. */
function lapLeft(laps: readonly LapRow[]): number {
  const last = laps.at(-1);
  if (!last) return 1;
  return last.lap_time_ms === null ? last.lap_number : last.lap_number + 1;
}

export function ownHeadline(
  drive: Pick<Drive, "start_position" | "ended_naturally">,
  laps: readonly LapRow[],
): { title: string; sub: string } {
  const last = laps.filter((lap) => lap.lap_time_ms !== null).at(-1);
  const start = drive.start_position || null;
  const place = last?.car_position || null;
  const noStart = "Your place at the start is not available.";
  const told: string[] = [];
  let title: string;

  if (!drive.ended_naturally) {
    title = `You left the race on lap ${lapLeft(laps)}.`;
    told.push(start ? `You started ${ordinal(start)}.` : noStart);
    if (last) {
      told.push(
        place
          ? `You were ${ordinal(place)} after lap ${last.lap_number}.`
          : `Your place after lap ${last.lap_number} is not available.`,
      );
    }
  } else if (place) {
    title = `You finished ${ordinal(place)}${start ? `, from ${ordinal(start)} on the grid` : ""}.`;
    if (!start) told.push(noStart);
  } else {
    title = "You finished the race.";
    told.push("Your place at the finish is not available.", start ? `You started ${ordinal(start)}.` : noStart);
  }

  const stops = stopsOn(laps);
  const pits = stops.map((stop) => stop.lap.lap_number);
  told.push(
    pits.length
      ? `${plural(stops.reduce((all, stop) => all + stop.count, 0), "pit stop")}, on ${pits.length > 1 ? "laps" : "lap"} ${list(pits)}.`
      : "No pit stop.",
  );
  return { title, sub: told.join(" ") };
}

/** The tyres before and after a stop. The lap of a change is the last one of the old stint. */
function tyresOfStop(lap: LapRow, stints: readonly StintRow[]): string {
  const before = stints.find((s) => s.stint_index === lap.stint_index)?.tyre_visual_compound_name;
  if (!before) return "The tyres are not available.";
  // The new stint has no lap if the race ended on the lap of the stop.
  const after = stints.find((s) => s.start_lap === lap.lap_number + 1);
  if (!after) return `Same tyres: ${before}.`;
  return `Tyre before: ${before}. Tyre after: ${after.tyre_visual_compound_name || "not available"}.`;
}

/** Each stop once: its lap, the time in the box and the tyres. */
export function ownStops(
  laps: readonly LapRow[],
  stints: readonly StintRow[],
): { lap: number; text: string }[] {
  return stopsOn(laps).map(({ lap, count }) => {
    const many = count > 1 ? `${count} stops, ` : "";
    const time =
      lap.pit_box_ms == null
        ? "the time in the box wasn't recorded"
        : `${seconds(lap.pit_box_ms, 1)} s in the box${count > 1 ? " together" : ""}`;
    return { lap: lap.lap_number, text: `Lap ${lap.lap_number}: ${many}${time}. ${tyresOfStop(lap, stints)}` };
  });
}

/** Where a car ended up against you, in words. "" for your own car. */
export function toYou(car: RaceCar, finished: boolean): string {
  if (car.out_on_lap !== null) return `Out, lap ${car.out_on_lap}`;
  if (car.is_player) return "";
  const laps = car.laps_behind;
  if (laps && (finished || car.gap_ms === null)) {
    return `${plural(Math.abs(laps), "lap")} ${laps > 0 ? "behind" : "ahead"}`;
  }
  return car.gap_ms === null ? MISSING : apart(car.gap_ms);
}

/** Minus is ahead of you. */
export function apart(ms: number): string {
  if (Math.abs(ms) < 50) return "level";
  return `${seconds(ms, 1)} s ${ms < 0 ? "ahead" : "behind"}`;
}

export function paceWords(car: RaceCar): string {
  const pace = car.usual_pace_ms;
  if (pace === null) return "There are too few laps to compare your pace.";
  const usual =
    Math.abs(pace) < EQUAL_PACE_MS
      ? "On a normal lap you were equally fast."
      : `On a normal lap you were ${seconds(pace)} s ${pace > 0 ? "faster" : "slower"}.`;
  return `${usual} You were faster on ${car.you_faster_laps} of ${plural(car.laps_compared, "lap")}.`;
}

/** "Soft → Hard (1 stop)" -> "Soft → Hard, 1 stop". */
export const tyreWords = (stints: string) =>
  stints ? stints.replace(/ \((\d+) (stops?)\)$/, (_, n, stops) => (n === "0" ? ", no stop" : `, ${n} ${stops}`)) : "not recorded";

/** What happened to you and the rival on one lap. */
export function lapWords(race: RaceResult, rival: RaceCar, lap: number): string {
  const me = race.cars.find((car) => car.is_player)!;
  const i = lap - 1;
  const told: string[] = [];
  const car = (of: RaceCar, time: string) =>
    [of.position[i] == null ? "" : ordinal(of.position[i]), time].filter(Boolean).join(", ");

  if (me.lap_ms[i] == null) told.push(`you have no time for this lap.`);
  else told.push(`you ${car(me, lapTime(me.lap_ms[i]))}.`);
  if (rival.lap_ms[i] == null) {
    told.push(`${rival.name} has no time for this lap.`);
  } else {
    const gap = rival.to_you_ms[i];
    const where = gap == null ? "" : Math.abs(gap) < 50 ? ", level with you" : `, ${apart(gap)}${gap > 0 ? " you" : " of you"}`;
    told.push(`${rival.name} ${car(rival, lapTime(rival.lap_ms[i]))}${where}.`);
  }
  if (race.pit_laps.includes(lap)) told.push("You pitted at the end of this lap.");
  if (race.safety_car_laps.includes(lap)) told.push("Safety car.");
  const now = race.conditions.filter((c) => c.from_lap <= lap).pop();
  if (now && lap <= race.laps_recorded) told.push(`${capital(now.weather)}, track ${celsius(now.track_temp_c)}, air ${celsius(now.air_temp_c)}.`);
  return `Lap ${lap}: ${told.join(" ")}`;
}

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

// --- the strips under the chart -------------------------------------------------------

export function tyreRuns(race: RaceResult): LapRun[] {
  return race.tyres.map(({ from_lap: from, to_lap: to, tyre }) => ({
    from,
    to,
    texts: [`${tyre}, ${plural(to - from + 1, "lap")}`, tyre, tyre.charAt(0)],
  }));
}

export function weatherRuns(race: RaceResult): LapRun[] {
  return race.conditions.map((c, i) => {
    const next = race.conditions[i + 1]?.from_lap;
    const temp = celsius(c.track_temp_c);
    return {
      from: c.from_lap,
      to: next !== undefined ? next - 1 : Math.max(race.laps_recorded, c.from_lap),
      texts: [
        `${capital(c.weather)}, track ${temp}, air ${celsius(c.air_temp_c)}`,
        `${capital(c.weather)}, track ${temp}`, `Track ${temp}`, temp],
    };
  });
}

/** Single marked laps, joined when they follow each other. */
export function markedRuns(laps: readonly number[], text: string): LapRun[] {
  const runs: { from: number; to: number }[] = [];
  for (const lap of laps) {
    const last = runs[runs.length - 1];
    if (last && lap === last.to + 1) last.to = lap;
    else runs.push({ from: lap, to: lap });
  }
  // Nothing is written in these blocks: text on their colours would be hard to read.
  return runs.map((run) => ({ ...run, texts: [], title: text }));
}

// --- the chart's axes -----------------------------------------------------------------

/** Seconds around you: at least 3 s each way, and all of the rival's gaps. */
export function gapRange(rival: RaceCar): [number, number] {
  const gaps = rival.to_you_ms.filter((v): v is number => v !== null).map((v) => v / 1000);
  const low = Math.min(-3, ...gaps);
  const high = Math.max(3, ...gaps);
  const spare = (high - low) * 0.12;
  return [low - spare, high + spare];
}

/** Lap times in ms. Pit laps and other slow laps fall below the chart, or they'd flatten it. */
export function paceRange(cars: readonly RaceCar[]): [number, number] {
  const times = cars
    .flatMap((car) => car.lap_ms)
    .filter((v): v is number => v !== null)
    .sort((a, b) => a - b);
  if (!times.length) return [0, 1];
  return [times[0] - 400, times[Math.floor(times.length * 0.9)] + 1500];
}

// --- events and tyre sets -------------------------------------------------------------

export type EventFilter = "all" | "overtake" | "penalty" | "fastest" | "end";

export function shownEvents(events: readonly RaceEvent[], yours: boolean, kind: EventFilter): RaceEvent[] {
  return events.filter(
    (e) =>
      (!yours || e.about_you !== null || e.kind === "winner") &&
      (kind === "all" || (kind === "end" ? e.kind === "retired" || e.kind === "winner" : e.kind === kind)),
  );
}

/** The sets of each compound, in the order the game lists them. */
export function setGroups(sets: readonly TyreSetRow[]) {
  const groups = new Map<string, { tyre: string; sets: number; available: number; mostWorn: number }>();
  for (const set of [...sets].sort((a, b) => a.set_index - b.set_index)) {
    const tyre = set.visual_compound;
    const group = groups.get(tyre) ?? { tyre, sets: 0, available: 0, mostWorn: 0 };
    group.sets += 1;
    group.available += set.available ? 1 : 0;
    group.mostWorn = Math.max(group.mostWorn, set.wear_pct);
    groups.set(tyre, group);
  }
  return [...groups.values()];
}

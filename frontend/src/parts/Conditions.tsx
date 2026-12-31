import { Fragment } from "react";
import type { CompareContext, Drive, LapContext } from "../api";
import * as format from "../format";

/** One drive's weather, temperatures, AI difficulty and assists, on one line. */
export function DriveConditions({ drive }: { drive: Drive }) {
  if (format.isAssettoCorsa(drive.game)) {
    // What the game didn't give is left out; no AI level means that there were no other cars.
    const { weather_name: weather, track_temp_c: track, air_temp_c: air, ai_difficulty: ai } = drive;
    const parts = [
      weather,
      track === null ? null : `track ${format.celsius(track)}`,
      air === null ? null : `air ${format.celsius(air)}`,
      ai === null ? null : `AI ${format.number(ai)}`,
      drive.assists_summary,
    ];
    return <>{parts.filter(Boolean).join(" · ")}</>;
  }
  return (
    <>
      {drive.weather_name} · track {format.celsius(drive.track_temp_c)} · air{" "}
      {format.celsius(drive.air_temp_c)} · AI {format.number(drive.ai_difficulty)} ·{" "}
      {drive.assists_summary}
    </>
  );
}

const words = (value: string | null | undefined) => value || format.MISSING;

/** The fields `differs` can name (R11.1): their label and how a lap's value is written. */
const CONDITIONS: Record<string, [string, (lap: LapContext) => string]> = {
  session_type_name: ["Session type", (c) => format.sessionType(words(c.session_type_name))],
  formula: ["Car type", (c) => words(c.car_type_name)],
  assists_summary: ["Assists", (c) => words(c.assists_summary)],
  tyre: ["Tyre", (c) => words(c.tyre)],
  tyre_age_laps: [
    "Tyre age",
    (c) => (c.tyre_age_laps === null ? format.MISSING : format.plural(c.tyre_age_laps, "lap")),
  ],
  fuel_in_tank_start: ["Fuel at the start", (c) => format.fuel(c.fuel_in_tank_start, c.game)],
  weather_name: ["Weather", (c) => words(c.weather_name)],
  track_temp_c: ["Track temperature", (c) => format.celsius(c.track_temp_c)],
  ai_difficulty: ["AI difficulty", (c) => format.number(c.ai_difficulty)],
  /* Only Assetto Corsa. */
  tyre_wear_start_pct: ["Tyre wear at the start", (c) => format.percent(c.tyre_wear_start_pct, 0)],
  air_temp_c: ["Air temperature", (c) => format.celsius(c.air_temp_c)],
  grip: ["Grip of the track", (c) => format.percent(c.grip == null ? null : c.grip * 100, 0)],
};

/** The words of one condition of a lap of Assetto Corsa, where "–" would say too little. */
function valueOfAssetto(name: string, lap: LapContext): string {
  const [, value] = CONDITIONS[name] ?? [name, () => format.MISSING];
  // No AI level means that there were no other cars.
  if (name === "ai_difficulty" && lap.ai_difficulty === null) return "no other cars";
  const written = value(lap);
  return written === format.MISSING ? "not known" : written;
}

function labelOf(name: string, assettoCorsa: boolean): string {
  if (assettoCorsa && name === "formula") return "Car";
  return CONDITIONS[name]?.[0] ?? name;
}

/** "Tyre age and grip of the track"; "AI" keeps its letters. */
function inSentence(names: readonly string[]): string {
  const labels = names.map((name) => {
    const label = labelOf(name, true);
    return label.startsWith("AI") ? label : label.toLowerCase();
  });
  return labels.length < 2 ? labels.join("") : `${labels.slice(0, -1).join(", ")} and ${labels.at(-1)}`;
}

/** What differs between the two laps of a comparison, or that nothing does (R11). */
export function Conditions({ context }: { context: CompareContext }) {
  const assettoCorsa = format.isAssettoCorsa(context.lap.game);
  // What neither lap knows can't be called the same (feature 012, R4.4).
  const unknown = context.not_known?.length
    ? `Not known for either lap: ${inSentence(context.not_known)}.`
    : "";
  if (context.differs.length === 0) {
    return <>{unknown ? `No known condition differs. ${unknown}` : "The conditions were the same."}</>;
  }
  return (
    <>
      Conditions that differ, this lap against the reference:{" "}
      {context.differs.map((name, i) => {
        const value = (lap: LapContext) =>
          assettoCorsa ? valueOfAssetto(name, lap) : (CONDITIONS[name]?.[1](lap) ?? format.MISSING);
        return (
          <Fragment key={name}>
            <span className="lap-differs">
              {labelOf(name, assettoCorsa)} <b>{value(context.lap)}</b> against{" "}
              <b>{value(context.reference)}</b>
              {i < context.differs.length - 1 ? " ·" : ""}
            </span>{" "}
          </Fragment>
        );
      })}
      {unknown}
    </>
  );
}

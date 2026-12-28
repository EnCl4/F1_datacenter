import { Fragment } from "react";
import type { CompareContext, Drive, LapContext } from "../calls";
import * as format from "../format";

/** One drive's weather, temperatures, AI difficulty and assists, on one line. */
export function DriveConditions({ drive }: { drive: Drive }) {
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
  fuel_in_tank_start: ["Fuel at the start", (c) => format.kg(c.fuel_in_tank_start)],
  weather_name: ["Weather", (c) => words(c.weather_name)],
  track_temp_c: ["Track temperature", (c) => format.celsius(c.track_temp_c)],
  ai_difficulty: ["AI difficulty", (c) => format.number(c.ai_difficulty)],
};

/** What differs between the two laps of a comparison, or that nothing does (R11). */
export function Conditions({ context }: { context: CompareContext }) {
  if (context.differs.length === 0) return <>The conditions were the same.</>;
  return (
    <>
      Conditions that differ, this lap against the reference:{" "}
      {context.differs.map((name, i) => {
        const [label, value] = CONDITIONS[name] ?? [name, () => format.MISSING];
        return (
          <Fragment key={name}>
            <span className="lap-differs">
              {label} <b>{value(context.lap)}</b> against <b>{value(context.reference)}</b>
              {i < context.differs.length - 1 ? " ·" : ""}
            </span>{" "}
          </Fragment>
        );
      })}
    </>
  );
}

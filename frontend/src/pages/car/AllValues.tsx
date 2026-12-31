/**
 * "All values": every number of each lap that the old car page showed, as tables. An
 * unfinished lap is here too. For Assetto Corsa, what that game doesn't give is left out.
 */
import { useState, type ReactNode } from "react";
import { WHEEL_NAMES, type LapCarRow, type LapRow } from "../../api";
import * as format from "../../format";
import { Head } from "../../parts/Head";
import { Toggles } from "../../parts/Toggles";
import { codes, CORNER_NAMES, CORNERS, DAMAGE, damageWords, ERS_MODES, FUEL_MIXES } from "./values";

type Table = "laps" | "condition" | "energy" | "temps" | "wheels";

const TABLES: readonly [Table, string][] = [
  ["laps", "Settings and track"],
  ["condition", "Damage"],
  ["energy", "Battery and fuel"],
  ["temps", "Tyre temperatures"],
  ["wheels", "Brakes, pressure and wear"],
];

const NOTES: Record<Table, string> = {
  laps: "A marked setting changed on that lap. A penalty and the warnings are the totals up to that lap.",
  condition: "Damage in %. A marked value went up on that lap.",
  energy: "Battery in MJ, fuel in kg. Balance is what was recovered minus what was used.",
  temps: "°C. The average of the lap, then the highest. On a lap with a tyre change, only the old set counts.",
  wheels: "Brakes in °C: the average of the lap, then the highest. Pressure in psi, average. Wear in % at the end of the lap.",
};

const AC_NOTES: Partial<Record<Table, string>> = {
  laps: "A marked setting changed on that lap.",
  condition: "The game gives no scale for damage, so only whether the car is damaged is shown.",
  energy: "Fuel in litres.",
};

interface Props {
  rows: readonly LapCarRow[];
  lapOf: ReadonlyMap<number, LapRow>;
  assettoCorsa: boolean;
  children: ReactNode;
}

export function AllValues({ rows, lapOf, assettoCorsa, children }: Props) {
  const [table, setTable] = useState<Table>("laps");
  const tables = assettoCorsa
    ? TABLES.map(([name, text]) => [name, name === "energy" ? "Fuel" : text] as const)
    : TABLES;
  return (
    <>
      <Head title="Every value, lap by lap." sub={(assettoCorsa && AC_NOTES[table]) || NOTES[table]}>
        {children}
      </Head>
      <div className="car-metrics">
        <Toggles label="Which values" options={tables} value={table} onChange={setTable} small />
      </div>
      <div className="scroll car-all" tabIndex={0} role="region" aria-label={tables.find(([t]) => t === table)![1]}>
        <table className="tight s">
          {table === "laps" && <Laps rows={rows} lapOf={lapOf} assettoCorsa={assettoCorsa} />}
          {table === "condition" && (assettoCorsa ? <Damaged rows={rows} /> : <Damage rows={rows} />)}
          {table === "energy" && (assettoCorsa ? <Fuel rows={rows} /> : <Energy rows={rows} />)}
          {table === "temps" && (assettoCorsa ? <SurfaceTemperatures rows={rows} /> : <Temperatures rows={rows} />)}
          {table === "wheels" && <Wheels rows={rows} lapOf={lapOf} assettoCorsa={assettoCorsa} />}
        </table>
      </div>
    </>
  );
}

const Titles = ({ names }: { names: readonly string[] }) => (
  <thead>
    <tr>
      {names.map((name, i) => (
        <th key={name} scope="col" className={i ? "n" : undefined}>
          {name}
        </th>
      ))}
    </tr>
  </thead>
);

/** A cell that is marked, with what the mark means for the pointer. */
const Cell = ({ mark, children }: { mark?: string; children: ReactNode }) => (
  <td className={mark ? "n car-mark" : "n"} title={mark}>
    {children}
  </td>
);

const changedOn = (row: LapCarRow, before: LapCarRow | undefined, column: "brake_bias" | "ers_modes" | "fuel_mix") =>
  row.settings_changed && (before === undefined || (row[column] ?? "") !== (before[column] ?? ""));

const damagedOn = (row: LapCarRow, before: LapCarRow | undefined, column: (typeof DAMAGE)[number][0]) =>
  row.damage_increased && (row[column] ?? 0) > (before?.[column] ?? 0);

function gap(ms: number | null, position: number | null): string {
  if (ms === null) return position === 1 ? "leader" : format.MISSING;
  return `${format.signedSeconds(ms)} s`;
}

/** The columns of the first table that Assetto Corsa doesn't give. */
const NOT_OF_ASSETTO = new Set(["Gap ahead", "ERS mode", "Fuel mix", "Warnings", "Penalty"]);
const LAP_COLUMNS = ["Lap", "Time", "Tyre", "Position", "Gap ahead", "Brake bias, %", "ERS mode", "Fuel mix", "Off track", "Warnings", "Penalty", "Notes"];

function Laps({ rows, lapOf, assettoCorsa }: { rows: readonly LapCarRow[]; lapOf: Props["lapOf"]; assettoCorsa: boolean }) {
  const f1 = !assettoCorsa;
  return (
    <>
      <Titles names={f1 ? LAP_COLUMNS : LAP_COLUMNS.filter((name) => !NOT_OF_ASSETTO.has(name))} />
      <tbody>
        {rows.map((row, i) => {
          const before = rows[i - 1];
          const lap = lapOf.get(row.lap_number);
          const changed = "This setting changed on this lap";
          const reason = lap?.exclusion_reason;
          const notes = [
            row.tyre_change_in_lap ? "tyre change" : "",
            lap?.is_in_lap ? "in lap" : "",
            lap?.is_out_lap ? "out lap" : "",
            lap && !lap.counts && reason !== "in_lap" && reason !== "out_lap"
              ? `doesn't count: ${format.exclusion(reason, lap.off_track_ms).toLowerCase()}`
              : "",
          ].filter(Boolean);
          return (
            <tr key={row.lap_number}>
              <th scope="row">{row.lap_number}</th>
              <td className="n">{format.lapTime(lap?.lap_time_ms)}</td>
              <td className="n">{lap?.tyre_visual_compound_name ?? format.MISSING}</td>
              <td className="n">{format.number(row.position_at_line)}</td>
              {f1 ? <td className="n">{gap(row.gap_ahead_ms_at_line, row.position_at_line)}</td> : null}
              <Cell mark={changedOn(row, before, "brake_bias") ? changed : undefined}>{codes(row.brake_bias)}</Cell>
              {f1 ? (
                <>
                  <Cell mark={changedOn(row, before, "ers_modes") ? changed : undefined}>
                    {codes(row.ers_modes, ERS_MODES)}
                  </Cell>
                  <Cell mark={changedOn(row, before, "fuel_mix") ? changed : undefined}>
                    {codes(row.fuel_mix, FUEL_MIXES)}
                  </Cell>
                </>
              ) : null}
              <td className="n">
                {format.number(row.excursions)}
                {row.excursion_m ? ` (${format.metres(row.excursion_m)})` : ""}
              </td>
              {f1 ? (
                <>
                  <td className="n">{format.number(row.corner_warnings)}</td>
                  <td className="n">{row.penalties_s === null ? format.MISSING : `${format.number(row.penalties_s)} s`}</td>
                </>
              ) : null}
              <td className="car-notes">{notes.join(", ")}</td>
            </tr>
          );
        })}
      </tbody>
    </>
  );
}

function Damage({ rows }: { rows: readonly LapCarRow[] }) {
  return (
    <>
      <Titles names={["Lap", ...DAMAGE.map(([, , name]) => name)]} />
      <tbody>
        {rows.map((row, i) => (
          <tr key={row.lap_number}>
            <th scope="row">{row.lap_number}</th>
            {DAMAGE.map(([column]) => (
              <Cell key={column} mark={damagedOn(row, rows[i - 1], column) ? "More damage on this lap" : undefined}>
                {format.number(row[column])}
              </Cell>
            ))}
          </tr>
        ))}
      </tbody>
    </>
  );
}

function Energy({ rows }: { rows: readonly LapCarRow[] }) {
  const two = (v: number | null) => format.number(v, 2);
  return (
    <>
      <Titles
        names={["Lap", "Battery at start", "Battery at end", "Used", "Recovered", "Balance", "Fuel at start", "Fuel at end", "Fuel used"]}
      />
      <tbody>
        {rows.map((row) => (
          <tr key={row.lap_number}>
            <th scope="row">{row.lap_number}</th>
            <td className="n">{two(row.ers_start_mj)}</td>
            <td className="n">{two(row.ers_end_mj)}</td>
            <td className="n">{two(row.ers_deployed_mj)}</td>
            <td className="n">{two(row.ers_harvested_mj)}</td>
            <td className="n">{format.signed(row.ers_balance_mj, 2)}</td>
            <td className="n">{format.number(row.fuel_start_kg, 1)}</td>
            <td className="n">{format.number(row.fuel_end_kg, 1)}</td>
            <td className="n">{two(row.fuel_used_kg)}</td>
          </tr>
        ))}
      </tbody>
    </>
  );
}

/** Assetto Corsa: damage only as yes or no, marked on the lap where it went up. */
function Damaged({ rows }: { rows: readonly LapCarRow[] }) {
  return (
    <>
      <Titles names={["Lap", "Damage"]} />
      <tbody>
        {rows.map((row) => (
          <tr key={row.lap_number}>
            <th scope="row">{row.lap_number}</th>
            <Cell mark={row.damage_increased ? "More damage on this lap" : undefined}>
              {damageWords(row.car_damage) ?? "not available"}
            </Cell>
          </tr>
        ))}
      </tbody>
    </>
  );
}

/** Assetto Corsa: its fuel is in litres, in the columns that are named after kilograms. */
function Fuel({ rows }: { rows: readonly LapCarRow[] }) {
  return (
    <>
      <Titles names={["Lap", "Fuel at start, L", "Fuel at end, L", "Fuel used, L"]} />
      <tbody>
        {rows.map((row) => (
          <tr key={row.lap_number}>
            <th scope="row">{row.lap_number}</th>
            <td className="n">{format.number(row.fuel_start_kg, 1)}</td>
            <td className="n">{format.number(row.fuel_end_kg, 1)}</td>
            <td className="n">{format.number(row.fuel_used_kg, 2)}</td>
          </tr>
        ))}
      </tbody>
    </>
  );
}

/** "96 / 99": the average, then the highest. */
const pair = (average: number | null, peak: number | null) =>
  `${format.number(average)} / ${format.number(peak)}`;

/** Two rows of titles: what, then which wheel. */
function WheelTitles({ groups }: { groups: readonly string[] }) {
  return (
    <thead>
      <tr>
        <th scope="col" rowSpan={2}>
          Lap
        </th>
        {groups.map((group) => (
          <th key={group} scope="colgroup" colSpan={4} className="car-group">
            {group}
          </th>
        ))}
      </tr>
      <tr>
        {groups.flatMap((group) =>
          CORNERS.map((w) => (
            <th key={`${group} ${w}`} scope="col" className="n">
              {WHEEL_NAMES[w]}
            </th>
          )),
        )}
      </tr>
    </thead>
  );
}

function Temperatures({ rows }: { rows: readonly LapCarRow[] }) {
  return (
    <>
      <WheelTitles groups={["Core", "Surface"]} />
      <tbody>
        {rows.map((row) => (
          <tr key={row.lap_number}>
            <th scope="row">{row.lap_number}</th>
            {CORNERS.map((w) => (
              <td key={w} className="n">
                {pair(row[`tyre_inner_avg_${w}`], row[`tyre_inner_max_${w}`])}
              </td>
            ))}
            {CORNERS.map((w) => (
              <td key={w} className="n">
                {pair(row[`tyre_surface_avg_${w}`], row[`tyre_surface_max_${w}`])}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </>
  );
}

/** Assetto Corsa: a row for each tyre, as its surface in three parts is too wide beside it. */
function SurfaceTemperatures({ rows }: { rows: readonly LapCarRow[] }) {
  return (
    <>
      <Titles names={["Lap", "Tyre", "Core", "Inner surface", "Middle surface", "Outer surface"]} />
      {rows.map((row) => (
        <tbody key={row.lap_number}>
          {CORNERS.map((w, i) => (
            <tr key={w}>
              {i ? null : (
                <th scope="rowgroup" rowSpan={CORNERS.length}>
                  {row.lap_number}
                </th>
              )}
              <td>{CORNER_NAMES[w]}</td>
              <td className="n">{pair(row[`tyre_inner_avg_${w}`], row[`tyre_inner_max_${w}`])}</td>
              <td className="n">{pair(row[`tyre_surface_in_avg_${w}`] ?? null, row[`tyre_surface_in_max_${w}`] ?? null)}</td>
              <td className="n">{pair(row[`tyre_surface_avg_${w}`], row[`tyre_surface_max_${w}`])}</td>
              <td className="n">{pair(row[`tyre_surface_out_avg_${w}`] ?? null, row[`tyre_surface_out_max_${w}`] ?? null)}</td>
            </tr>
          ))}
        </tbody>
      ))}
    </>
  );
}

function Wheels({ rows, lapOf, assettoCorsa }: { rows: readonly LapCarRow[]; lapOf: Props["lapOf"]; assettoCorsa: boolean }) {
  // Not every car of Assetto Corsa has brake temperatures.
  const brakes = !assettoCorsa || rows.some((row) => CORNERS.some((w) => row[`brake_max_${w}`] !== null));
  return (
    <>
      <WheelTitles groups={brakes ? ["Brakes", "Pressure", "Wear"] : ["Pressure", "Wear"]} />
      <tbody>
        {rows.map((row) => (
          <tr key={row.lap_number}>
            <th scope="row">{row.lap_number}</th>
            {brakes &&
              CORNERS.map((w) => (
                <td key={w} className="n">
                  {pair(row[`brake_avg_${w}`], row[`brake_max_${w}`])}
                </td>
              ))}
            {CORNERS.map((w) => (
              <td key={w} className="n">
                {format.number(row[`pressure_avg_${w}`], 1)}
              </td>
            ))}
            {CORNERS.map((w) => (
              <td key={w} className="n">
                {format.number(lapOf.get(row.lap_number)?.[`tyre_wear_${w}`], 1)}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </>
  );
}

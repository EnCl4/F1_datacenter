import type { LapRow, StintRow, Wheel } from "../../api";
import { WHEEL_NAMES, WHEELS } from "../../api";
import { exclusion, lapTime, MISSING, number, percent, sectorTime } from "../../format";
import { drivenStints, sectorsOf } from "./summary";

const SHORT: Record<Wheel, string> = { fl: "FL", fr: "FR", rl: "RL", rr: "RR" };

/** Every lap of the drive with all its values, and the stints (R10.1). */
export function AllLaps({
  laps,
  stints,
  race,
  assettoCorsa,
  onLap,
}: {
  laps: readonly LapRow[];
  stints: readonly StintRow[];
  /** Position is shown only in races. */
  race: boolean;
  assettoCorsa: boolean;
  onLap: (lap: number) => void;
}) {
  // As many sectors as the circuit has. A column that no lap has a value for is left out,
  // where the game may not give it at all.
  const sectors = sectorsOf(laps, assettoCorsa);
  const given = (values: (lap: LapRow) => unknown) => !assettoCorsa || laps.some((l) => values(l) != null);
  const ages = given((l) => l.tyre_age_laps);
  const worn = WHEELS.filter((w) => given((l) => l[`tyre_wear_${w}`]));
  const driven = drivenStints(stints, assettoCorsa);
  return (
    <>
      {driven.length ? (
        <p className="s" style={{ marginBottom: 8 }}>
          <span className="m">Stints: </span>
          {driven
            .map((s) => {
              const to = s.end_lap === null || s.end_lap === s.start_lap ? "" : `–${s.end_lap}`;
              return `${to ? "laps" : "lap"} ${s.start_lap}${to} ${s.tyre_visual_compound_name}`;
            })
            .join(" · ")}
        </p>
      ) : null}
      {laps.length ? (
        <div className="scroll">
          <table className="tight s">
            <thead>
              <tr>
                <th>Lap</th>
                <th className="n">Time</th>
                {sectors.names.map((name) => (
                  <th key={name} className="n">
                    {name}
                  </th>
                ))}
                <th>Tyre</th>
                {ages ? <th className="n">Age in laps</th> : null}
                {worn.map((w) => (
                  <th key={w} className="n">
                    <abbr title={`${WHEEL_NAMES[w]} wear`}>{SHORT[w]} wear</abbr>
                  </th>
                ))}
                {race ? <th className="n">Position</th> : null}
                <th>Counts</th>
              </tr>
            </thead>
            <tbody>
              {laps.map((lap) => (
                <tr key={lap.lap_number}>
                  <td>
                    {lap.lap_time_ms === null ? (
                      lap.lap_number
                    ) : (
                      <button
                        type="button"
                        className="s"
                        style={{ padding: "0 8px", minWidth: 36 }}
                        aria-label={`Open lap ${lap.lap_number}`}
                        onClick={() => onLap(lap.lap_number)}
                      >
                        {lap.lap_number}
                      </button>
                    )}
                  </td>
                  <td className="n">{lapTime(lap.lap_time_ms)}</td>
                  {sectors.of(lap).map((ms, i) => (
                    <td key={i} className="n">
                      {sectorTime(ms)}
                    </td>
                  ))}
                  <td>{lap.tyre_visual_compound_name || MISSING}</td>
                  {ages ? <td className="n">{number(lap.tyre_age_laps)}</td> : null}
                  {worn.map((w) => (
                    <td key={w} className="n">
                      {percent(lap[`tyre_wear_${w}`], 0)}
                    </td>
                  ))}
                  {race ? <td className="n">{lap.car_position || MISSING}</td> : null}
                  <td>
                    {lap.counts ? "Yes" : `No: ${exclusion(lap.exclusion_reason, lap.off_track_ms) || MISSING}`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="m">No lap was recorded.</p>
      )}
    </>
  );
}

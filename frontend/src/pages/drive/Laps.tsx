import type { LapRow, StintRow, Wheel } from "../../calls";
import { WHEEL_NAMES, WHEELS } from "../../calls";
import { exclusion, lapTime, MISSING, number, percent, sectorTime } from "../../format";

const SHORT: Record<Wheel, string> = { fl: "FL", fr: "FR", rl: "RL", rr: "RR" };

/** Every lap of the drive with all its values, and the stints (R10.1). */
export function AllLaps({
  laps,
  stints,
  race,
  onLap,
}: {
  laps: readonly LapRow[];
  stints: readonly StintRow[];
  /** Position is shown only in races. */
  race: boolean;
  onLap: (lap: number) => void;
}) {
  return (
    <>
      {stints.length ? (
        <p className="s" style={{ marginBottom: 8 }}>
          <span className="m">Stints: </span>
          {stints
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
                <th className="n">Sector 1</th>
                <th className="n">Sector 2</th>
                <th className="n">Sector 3</th>
                <th>Tyre</th>
                <th className="n">Age in laps</th>
                {WHEELS.map((w) => (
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
                  <td className="n">{sectorTime(lap.sector1_ms)}</td>
                  <td className="n">{sectorTime(lap.sector2_ms)}</td>
                  <td className="n">{sectorTime(lap.sector3_ms)}</td>
                  <td>{lap.tyre_visual_compound_name || MISSING}</td>
                  <td className="n">{number(lap.tyre_age_laps)}</td>
                  {WHEELS.map((w) => (
                    <td key={w} className="n">
                      {percent(lap[`tyre_wear_${w}`], 0)}
                    </td>
                  ))}
                  {race ? <td className="n">{lap.car_position || MISSING}</td> : null}
                  <td>{lap.counts ? "Yes" : `No: ${exclusion(lap.exclusion_reason) || MISSING}`}</td>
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

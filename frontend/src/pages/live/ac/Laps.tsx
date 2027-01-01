/** The driver's laps of this drive, the newest first. */
import { lapTime, MISSING, sectorTime } from "../../../format";
import { bestAcLap } from "../../../live/ac";
import { useLive } from "../common";
import { acLapNote } from "./words";

/** So many fit without scrolling. */
const SHOWN = 7;

export function Laps() {
  const laps = useLive((s) => s.ac.laps);
  const best = bestAcLap(laps);
  const shown = [...(laps ?? [])].reverse().slice(0, SHOWN);
  const sectors = Math.max(0, ...shown.map((l) => l.sectors?.length ?? 0));
  const columns = Array.from({ length: sectors }, (_, i) => i);
  return (
    <section className="pan ac-laps">
      <div className="l">Your laps</div>
      {shown.length ? (
        <table>
          <thead>
            <tr>
              <th>Lap</th>
              <th>Time</th>
              {columns.map((i) => (
                <th key={i}>S{i + 1}</th>
              ))}
              <th>Note</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((lap) => (
              <tr key={lap.lap}>
                <td>{lap.lap || MISSING}</td>
                <td>{lapTime(lap.ms)}</td>
                {columns.map((i) => (
                  <td key={i}>{sectorTime(lap.sectors?.[i])}</td>
                ))}
                <td className="m">{acLapNote(lap, lap === best)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="m">No lap is finished yet.</p>
      )}
    </section>
  );
}

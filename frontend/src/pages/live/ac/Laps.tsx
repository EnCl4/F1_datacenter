/**
 * The driver's laps of this drive, the newest first. Above them the lap being driven, sector by
 * sector, and how far each is from the reference lap, which is named below (R3.2, R3.5).
 */
import { lapTime, MISSING, sectorTime, signed } from "../../../format";
import { bestAcLap } from "../../../live/ac";
import { known } from "../../../live/types";
import { useLive, useStore } from "../common";
import { acLapNote, differsLines, referenceLine, sectorRows } from "./words";

/** So many fit without scrolling. */
const SHOWN = 4;

export function Laps() {
  const laps = useLive((s) => s.ac.laps);
  useLive((s) => `${s.ac.fast?.lap} ${s.ac.fast?.sector} ${JSON.stringify(s.ac.fast?.sectors)}`);
  const race = useLive((s) => s.ac.race);
  const fast = useStore().ac.fast;
  const { ref, rows } = sectorRows(fast, race);
  const best = bestAcLap(laps);
  const shown = [...(laps ?? [])].reverse().slice(0, SHOWN);
  const sectors = Math.max(rows.length, ...shown.map((l) => l.sectors?.length ?? 0));
  const columns = Array.from({ length: sectors }, (_, i) => i);
  const line = referenceLine(race);
  const differs = differsLines(race?.reference?.differs, 3);
  return (
    <section className="pan ac-laps">
      <div className="l">Your laps</div>
      {shown.length || rows.length ? (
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
            {rows.length ? (
              <tr className="now">
                <td>{known(fast?.lap) ? `${fast.lap}, now` : "Now"}</td>
                <td />
                {columns.map((i) => (
                  <td key={i}>{rows[i]?.now ? <span className="m">now</span> : sectorTime(rows[i]?.ms)}</td>
                ))}
                <td />
              </tr>
            ) : null}
            {ref === null ? null : (
              <tr className="against">
                <td colSpan={2}>Now against {ref.toLowerCase()}</td>
                {columns.map((i) => {
                  const diff = rows[i]?.diff_ms;
                  return (
                    <td key={i} className={!known(diff) || !diff ? undefined : diff > 0 ? "lo" : "ga"}>
                      {known(diff) ? `${signed(diff / 1000, 3)} s` : MISSING}
                    </td>
                  );
                })}
                <td />
              </tr>
            )}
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
      ) : null}
      {shown.length ? null : <p className="m">No lap is finished yet.</p>}
      <div className="ac-reference">
        {line ? <p>{[line, ...differs].join(". ")}</p> : null}
      </div>
    </section>
  );
}

/** This lap sector by sector, and the lap it is measured against (R3.2, R3.5). */
import { MISSING, sectorTime, signed } from "../../../format";
import { known } from "../../../live/types";
import { useLive, useStore } from "../common";
import { differsLines, referenceLine, sectorRows } from "./words";

export function Sectors() {
  useLive((s) => `${s.ac.fast?.sector} ${JSON.stringify(s.ac.fast?.sectors)}`);
  const race = useLive((s) => s.ac.race);
  const finished = race?.finished === true;
  const { ref, rows } = sectorRows(useStore().ac.fast, race);
  const line = referenceLine(race);
  return (
    <section className="pan ac-sectors">
      <div className="l">This lap, sector by sector</div>
      {rows.length ? (
        <table>
          <thead>
            <tr>
              <th>Sector</th>
              <th>This lap</th>
              {ref === null ? null : (
                <>
                  <th>{ref}</th>
                  <th>Difference</th>
                </>
              )}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.n}>
                <td>
                  {row.n}
                  {row.now ? <span className="m"> now</span> : null}
                </td>
                <td>{sectorTime(row.ms)}</td>
                {ref === null ? null : (
                  <>
                    <td className="m">{sectorTime(row.ref_ms)}</td>
                    <td className={!known(row.diff_ms) || !row.diff_ms ? undefined : row.diff_ms > 0 ? "lo" : "ga"}>
                      {known(row.diff_ms) ? `${signed(row.diff_ms / 1000, 3)} s` : MISSING}
                    </td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="m">{finished ? "The race is over" : "No sector times yet"}</p>
      )}
      <div className="ac-reference">
        {line ? <p>{line}</p> : null}
        {differsLines(race?.reference?.differs).map((text) => (
          <p key={text} className="m">
            {text}
          </p>
        ))}
      </div>
    </section>
  );
}

/** The driver's laps of this drive (R3.9). */
import { lapTime, MISSING, number, signed } from "../../format";
import { isRace, known, worstWheel, type LiveLap } from "../../live/types";
import { TyreMark, useLive, useStore } from "./common";
import { lapNote } from "./words";

/** The quickest lap of this drive that counts. */
export function bestLap(laps: readonly LiveLap[] | null | undefined): LiveLap | null {
  let best: LiveLap | null = null;
  for (const lap of laps ?? []) {
    if (lap.counts === true && known(lap.ms) && (!best || lap.ms < best.ms!)) best = lap;
  }
  return best;
}

const sector = (ms: number | null) => (known(ms) && ms > 0 ? number(ms / 1000, 1) : MISSING);

export function Laps() {
  const laps = useLive((s) => s.data.laps);
  useLive((s) => s.data.drive);
  const racing = isRace(useStore().data);
  const best = bestLap(laps);
  const shown = [...(laps ?? [])].reverse();
  const heads = racing
    ? ["Lap", "", "Time", "To best", "Sector 1", "Sector 2", "Sector 3", "Tyre", "Worst wear"]
    : ["Lap", "", "Time", "To best", "S1", "S2", "S3"];
  return (
    <section className="pan">
      <h2>Your laps</h2>
      {shown.length ? (
        <table className="laps">
          <thead>
            <tr>
              {heads.map((head, i) => (
                <th key={i}>{head}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((lap) => {
              const worst = worstWheel(lap.wear);
              return (
                <tr key={lap.lap} className={lap === best ? "near" : undefined}>
                  <td>{lap.lap || MISSING}</td>
                  <td className="m">{lapNote(lap, lap === best)}</td>
                  <td>{lapTime(lap.ms)}</td>
                  <td>
                    {best && lap !== best && known(lap.ms) ? signed((lap.ms - best.ms!) / 1000, 2) : ""}
                  </td>
                  <td>{sector(lap.s1)}</td>
                  <td>{sector(lap.s2)}</td>
                  <td>{sector(lap.s3)}</td>
                  {racing ? (
                    <>
                      <td>
                        <TyreMark type={lap.tyre} /> {lap.age ?? MISSING}
                      </td>
                      <td>{known(worst) ? `${number(worst)} %` : MISSING}</td>
                    </>
                  ) : null}
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : (
        <p className="m">No lap is finished yet.</p>
      )}
    </section>
  );
}

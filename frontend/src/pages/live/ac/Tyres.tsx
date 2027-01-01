/**
 * The four tyres: surface temperature inside, in the middle and outside, pressure and wear. The
 * shade only follows the number; nothing calls a tyre cold or hot (R2.7). The pressure at the
 * top is the one of now; the line below it is the average of the last lap and its difference to
 * the best laps, so that the two can't be mixed up (R8.6).
 */
import { MISSING, number } from "../../../format";
import { degrees, shade } from "../../../live/ac";
import { known } from "../../../live/types";
import { useLive } from "../common";
import { pressureLine, pressureNote, tyreTitle } from "./words";

const CORNERS = ["Front left", "Front right", "Rear left", "Rear right"];

export function Tyres() {
  const car = useLive((s) => s.ac.car);
  const coach = useLive((s) => s.ac.coach);
  return (
    <section className="pan ac-tyres">
      <div className="l">{tyreTitle(car)}: inside, middle, outside</div>
      <div className="ac-wheels">
        {CORNERS.map((corner, i) => {
          const tyre = car?.tyres?.[i];
          return (
            <div key={corner} role="group" aria-label={corner}>
              <div className="row sp">
                <b>{corner}</b>
                <span>{known(tyre?.psi) ? `${number(tyre.psi, 1)} psi` : `${MISSING} psi`}</span>
              </div>
              <div className="ac-surface">
                {[tyre?.in_c, tyre?.mid_c, tyre?.out_c].map((c, part) => (
                  <span key={part} className={`sh${shade(c ?? null) ?? 0}`}>
                    {degrees(c ?? null)}
                  </span>
                ))}
              </div>
              {pressureLine(coach, i) ? <div className="avg">{pressureLine(coach, i)}</div> : null}
              <div className="m">Wear {known(tyre?.wear) ? `${number(tyre.wear, 1)} %` : MISSING}</div>
            </div>
          );
        })}
      </div>
      <div className="m ac-bottom">
        <p>{pressureNote(coach)}</p>
        <p>The shade follows the temperature.</p>
      </div>
    </section>
  );
}

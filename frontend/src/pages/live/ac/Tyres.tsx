/**
 * The four tyres: surface temperature inside, in the middle and outside, pressure and wear. The
 * shade only follows the number; nothing calls a tyre cold or hot (R2.7).
 */
import { MISSING, number } from "../../../format";
import { degrees, shade } from "../../../live/ac";
import { known } from "../../../live/types";
import { useLive } from "../common";
import { tyreTitle } from "./words";

const CORNERS = ["Front left", "Front right", "Rear left", "Rear right"];

export function Tyres() {
  const car = useLive((s) => s.ac.car);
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
              <div className="m">Wear {known(tyre?.wear) ? `${number(tyre.wear, 1)} %` : MISSING}</div>
            </div>
          );
        })}
      </div>
      <p className="m ac-bottom">Surface temperature of each tyre. The shade follows the number.</p>
    </section>
  );
}

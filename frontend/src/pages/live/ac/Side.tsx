/** Conditions and car, and what the page can't show yet: the other cars and a stop. */
import { MISSING, number } from "../../../format";
import { damageWords } from "../../car/values";
import { known } from "../../../live/types";
import { useLive } from "../common";

const withUnit = (value: number | null | undefined, digits: number, unit: string) =>
  known(value) ? `${number(value, digits)} ${unit}` : MISSING;

export function Conditions() {
  const car = useLive((s) => s.ac.car);
  const damage = car?.damage?.every(known) ? damageWords(car.damage as number[]) : null;
  const values: [string, string][] = [
    ["Air", withUnit(car?.air_c, 0, "°C")],
    ["Track", withUnit(car?.track_c, 0, "°C")],
    ["Grip", withUnit(car?.grip, 0, "%")],
    ["Brake balance", withUnit(car?.bias, 1, "%")],
    ["Damage", damage ?? MISSING],
  ];
  return (
    <section className="pan">
      <div className="l">Conditions and car</div>
      <div className="ac-values">
        {values.map(([name, value]) => (
          <div key={name}>
            <div className="l">{name}</div>
            <div className="v">{value}</div>
          </div>
        ))}
      </div>
    </section>
  );
}

export function Others() {
  return (
    <section className="pan">
      <div className="l">Cars around you</div>
      <p>The other cars aren't shown yet.</p>
      <div className="ac-bottom">
        <div className="l">Next stop</div>
        <p>No plan for stops in this version.</p>
      </div>
    </section>
  );
}

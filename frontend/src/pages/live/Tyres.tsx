/** Tyres and brakes: temperature, pressure and wear of each wheel, and wear per lap (R3.4). */
import { MISSING, number, plural } from "../../format";
import { wearPerLap } from "../../live/forecast";
import { isRace, known, tyreName, type Wheel } from "../../live/types";
import { TyreMark, useLive, useStore } from "./common";

/** "hot", "cold" or "", from the prototype: the game shows its tyres in these ranges. */
export const heat = (c: number | null | undefined): "" | "hot" | "cold" =>
  !known(c) ? "" : c < 83 ? "cold" : c > 112 ? "hot" : "";

function One({ wheel, name, left }: { wheel: Wheel | undefined; name: string; left?: boolean }) {
  const hot = heat(wheel?.c);
  const wear = wheel?.wear;
  const tyre = (
    <div key="t" className={hot ? "wt ex" : "wt"} aria-label={`${name}, wear`} role="img">
      {known(wear) ? <i style={{ height: `${Math.max(0, 100 - wear)}%` }} /> : null}
      <b>{known(wear) ? `${number(wear)} %` : MISSING}</b>
    </div>
  );
  const text = (
    <div key="x">
      <div className="r temp">
        {known(wheel?.c) ? `${number(wheel.c)} °C` : MISSING}
        {hot ? `, ${hot}` : ""}
      </div>
      <div className="m">{known(wheel?.psi) ? `${number(wheel.psi, 1)} psi` : MISSING}</div>
      <div className="m">Brake {known(wheel?.brake_c) ? `${number(wheel.brake_c)} °C` : MISSING}</div>
    </div>
  );
  return <div className={left ? "w lt" : "w"}>{left ? [text, tyre] : [tyre, text]}</div>;
}

export function Tyres() {
  const car = useLive((s) => s.data.car);
  useLive((s) => s.data.laps);
  useLive((s) => s.data.drive);
  const state = useStore().data;
  const name = tyreName(car?.tyre);
  const rate = isRace(state) ? wearPerLap(state) : null;
  const words = [
    name,
    known(car?.tyre_age) ? `${plural(car.tyre_age, "lap")} old` : null,
    known(rate) ? `${number(rate, 1)} % a lap` : null,
  ].filter(Boolean);
  const [fl, fr, rl, rr] = car?.tyres ?? [];
  return (
    <section className="pan">
      <div className="row sp">
        <h2>Tyre wear and brakes</h2>
        <span className="m">
          <TyreMark type={car?.tyre} /> {words.join(", ")}
        </span>
      </div>
      <div className="wheels">
        <div>
          <One wheel={fl} name="Front left" left />
          <One wheel={rl} name="Rear left" left />
        </div>
        <svg viewBox="0 0 60 200" className="outline" aria-hidden="true">
          <path
            d="M26 4h8l3 40 9 26v50l-6 20v34H20v-34l-6-20V70l9-26z"
            fill="none"
            stroke="var(--mut)"
            strokeWidth="1.5"
          />
          <path d="M6 8h48M8 186h44" stroke="var(--mut)" strokeWidth="3" />
        </svg>
        <div>
          <One wheel={fr} name="Front right" />
          <One wheel={rr} name="Rear right" />
        </div>
      </div>
    </section>
  );
}

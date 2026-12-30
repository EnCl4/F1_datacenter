/** Battery and fuel (R3.5). */
import { MINUS, MISSING, number, signed } from "../../format";
import { isRace, known } from "../../live/types";
import { useLive, useStore } from "./common";

const MODES = ["Off", "Medium", "Hotlap", "Overtake"];

export function Energy() {
  const car = useLive((s) => s.data.car);
  useLive((s) => s.data.drive);
  const state = useStore().data;
  const racing = isRace(state);
  const fuel = racing ? car?.fuel_laps : null;
  const short = known(fuel) && fuel < 0;
  const share = (value: number | null | undefined) => (known(value) ? `${number(value)} %` : MISSING);
  return (
    <section className="pan">
      <h2>Energy and fuel</h2>
      <div className="energy">
        <div>
          <div className="row sp">
            <span className="v r">{share(car?.battery)}</span>
            <span className="m">{known(car?.mode) ? (MODES[car.mode] ?? MISSING) : MISSING}</span>
          </div>
          <div className="meter" role="img" aria-label="Battery">
            {known(car?.battery) ? <i style={{ width: `${Math.min(100, car.battery)}%` }} /> : null}
          </div>
          <div className="m">
            This lap: {MINUS}
            {share(car?.used)} used, +{share(car?.gained)} gained
          </div>
        </div>
        <div>
          <div className={short ? "v r lo" : "v r"}>
            {known(fuel) ? `${signed(fuel, 1)} laps` : MISSING}
          </div>
          <div className="m">
            {!racing
              ? state.drive?.kind === "trial"
                ? "No fuel count in a time trial"
                : "Fuel to spare is counted in a race"
              : !known(fuel)
                ? "Fuel not known"
                : short
                  ? "short at the end"
                  : "to spare at the end"}
          </div>
        </div>
      </div>
    </section>
  );
}

/** Every car: in a race by position, else by best lap (R3.7, R6.3). */
import { lapTime, MISSING, number, signed } from "../../format";
import { isRace, known, type RaceCar } from "../../live/types";
import { TyreMark, useLive, useStore } from "./common";
import { nameOf } from "./words";

export function Cars() {
  const race = useLive((s) => s.data.race);
  useLive((s) => s.data.drive);
  const state = useStore().data;
  const me = state.drive?.me ?? null;
  const racing = isRace(state);
  const cars = (race?.cars ?? []).flatMap((car, i) => (car ? [{ car, i }] : []));
  const last = (value: number | null) => (known(value) && value > 0 ? value : Infinity);
  cars.sort((a, b) =>
    racing
      ? last(a.car.pos) - last(b.car.pos)
      : last(a.car.best_ms) - last(b.car.best_ms),
  );
  const mine = me === null ? null : race?.cars[me]?.pos;
  const fastest = cars[0]?.car.best_ms ?? null;

  const toYou = (i: number, car: RaceCar) => {
    if (i === me) return "";
    if (car.out) return "out";
    const now = state.fast?.cars[i];
    if ((now?.[3] ?? 0) > 0) return "pits";
    return known(now?.[2]) ? signed(-now[2], 1) : MISSING;
  };
  const toBest = (car: RaceCar) =>
    known(car.best_ms) && known(fastest) && car.best_ms !== fastest
      ? signed((car.best_ms - fastest) / 1000, 3)
      : "";

  return (
    <section className="pan">
      <h2>All cars</h2>
      <table className="cars">
        <thead>
          <tr>
            <th aria-label="Position" />
            <th aria-label="Name" />
            <th>{racing ? "To you" : "To best"}</th>
            <th>Last lap</th>
            <th>Best lap</th>
            <th>Tyre</th>
            <th>Stops</th>
            <th>Pen.</th>
          </tr>
        </thead>
        <tbody>
          {cars.map(({ car, i }, place) => {
            const near = racing && known(mine) && known(car.pos) && Math.abs(car.pos - mine) === 1;
            return (
              <tr key={i} className={i === me ? "me" : near ? "near" : undefined}>
                <td className="m">{(racing ? car.pos : place + 1) ?? MISSING}</td>
                <td className="name" title={nameOf(state, i)}>
                  {nameOf(state, i)}
                </td>
                <td>{racing ? toYou(i, car) : toBest(car)}</td>
                <td>{lapTime(car.last_ms)}</td>
                <td className="m">{lapTime(car.best_ms)}</td>
                <td>
                  <TyreMark type={car.tyre} /> <span className="age">{car.age ?? MISSING}</span>
                </td>
                <td>{car.stops ?? MISSING}</td>
                <td className={car.penalty_s ? "lo" : "m"}>
                  {car.penalty_s ? `${number(car.penalty_s)} s` : ""}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}

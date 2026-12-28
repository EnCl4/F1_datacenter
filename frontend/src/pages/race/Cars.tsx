import { useState } from "react";
import type { RaceCar, RaceResult } from "../../calls";
import { lapTime, MISSING, number } from "../../format";
import { toYou, tyreWords } from "./words";

const Fastest = ({ car }: { car: RaceCar }) =>
  car.fastest_of_race ? (
    <span className="s" title="Fastest lap of the race">
      {" "}
      ★
    </span>
  ) : null;

/** The result, or the order when the recording ended. Picking a row changes the rival. */
export function Standings({
  race,
  rival,
  onRival,
}: {
  race: RaceResult;
  rival: RaceCar;
  onRival: (carIdx: number) => void;
}) {
  return (
    <div>
      <h2>{race.finished ? "Result" : `Order after lap ${race.laps_recorded}`}</h2>
      <div className="srow rcar m s">
        <span />
        <span>Driver</span>
        <span>Best lap</span>
        <span>To you</span>
      </div>
      {race.cars.map((car) => {
        const cells = (
          <>
            <span>{number(car.place)}</span>
            <span className="nm">{car.is_player ? "You" : car.name}</span>
            <span>
              {lapTime(car.best_lap_ms)}
              <Fastest car={car} />
            </span>
            <span>{toYou(car, race.finished)}</span>
          </>
        );
        return car.is_player ? (
          <div key={car.car_idx} className="srow rcar r me">
            {cells}
          </div>
        ) : (
          <button
            key={car.car_idx}
            type="button"
            className="srow rcar r"
            aria-pressed={car === rival}
            disabled={!car.lap_ms.length}
            onClick={() => onRival(car.car_idx)}
          >
            {cells}
          </button>
        );
      })}
      <p className="m s" style={{ marginTop: 8 }}>
        ★ fastest lap of the race.{" "}
        {race.finished ? "Gaps are at the finish line, before penalties." : "Gaps are at your last lap."}
      </p>
    </div>
  );
}

/** What the narrow list has no room for: the order by best lap, laps driven and tyres. */
export function AllCars({ race }: { race: RaceResult }) {
  const [open, setOpen] = useState(false);
  const byBest = [...race.cars].sort((a, b) => (a.best_lap_ms ?? Infinity) - (b.best_lap_ms ?? Infinity));
  return (
    <div className="rule">
      <button type="button" className="s" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? "Hide all cars" : "All cars: best laps and tyres"}
      </button>
      {open && (
        <table className="tight" style={{ marginTop: 12 }}>
          <thead>
            <tr>
              <th className="n">By best lap</th>
              <th>Driver</th>
              <th className="n">Best lap</th>
              <th className="n">{race.finished ? "Finished" : "Place"}</th>
              <th className="n">Laps</th>
              <th>Tyres</th>
            </tr>
          </thead>
          <tbody>
            {byBest.map((car, i) => (
              <tr key={car.car_idx} style={car.is_player ? { fontWeight: 600 } : undefined}>
                <td className="n r">{car.best_lap_ms === null ? MISSING : i + 1}</td>
                <td>{car.is_player ? "You" : car.name}</td>
                <td className="n r">{lapTime(car.best_lap_ms)}</td>
                <td className="n r">{number(car.place)}</td>
                <td className="n r">{car.lap_ms.length}</td>
                <td className="s">{tyreWords(car.stints)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

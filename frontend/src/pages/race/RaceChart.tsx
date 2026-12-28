import { useState } from "react";
import type { RaceCar, RaceResult } from "../../calls";
import { LapChart, LapRuns, type LapLine } from "../../draw/LapChart";
import { clamp, roundTicks } from "../../draw/scale";
import { lapTime, number, ordinal, signed } from "../../format";
import { gapRange, lapWords, markedRuns, paceRange, tyreRuns, weatherRuns } from "./words";

export type Show = "positions" | "gap" | "pace";

/** One line per car, with your tyres, the weather, your pit stops and the safety car below. */
export function RaceChart(props: {
  race: RaceResult;
  rival: RaceCar;
  show: Show;
  onRival: (carIdx: number) => void;
  onOpenLap: (lap: number) => void;
}) {
  const { race, rival, show } = props;
  const me = race.cars.find((car) => car.is_player)!;
  const count = Math.max(race.laps_recorded, ...race.cars.map((car) => car.lap_ms.length));
  const laps = Array.from({ length: count }, (_, i) => i + 1);
  const [pointed, setPointed] = useState<number | null>(null);
  const lap = clamp(pointed ?? race.laps_recorded, 1, count);

  const line = (car: RaceCar): LapLine => {
    const picked = car === me || car === rival;
    const values =
      show === "positions" ? car.position : show === "pace" ? car.lap_ms : car.to_you_ms.map((v) => (v === null ? null : v / 1000));
    return {
      values,
      colour: car === me ? "var(--me)" : car === rival ? "var(--ink)" : "var(--road)",
      width: car === me ? 4 : car === rival ? 3 : 1.5,
      id: car === me ? undefined : car.car_idx,
      name: car === me ? "You" : car.name,
      named: picked,
      strong: picked,
      stopped: show === "positions" && car.out_on_lap !== null,
    };
  };
  const lines = [...race.cars.filter((car) => car !== me && car !== rival), rival, me].map(line);

  const range = show === "gap" ? gapRange(rival) : show === "pace" ? paceRange([me, rival]) : [1, race.cars.length];
  const axis = {
    positions: {
      title: "Position of every car on each lap",
      ticks: [1, 5, 10, 15, 20].filter((n) => n <= race.cars.length),
      format: (v: number) => ordinal(Math.round(v)),
    },
    gap: {
      title: "Seconds between you and the other cars on each lap",
      ticks: roundTicks(range[0], range[1]),
      format: (v: number) => `${signed(v, Number.isInteger(v) ? 0 : 1).replace("±", "")} s`,
    },
    pace: {
      title: "Lap time of every car on each lap",
      ticks: roundTicks(range[0], range[1]),
      // Tenths are enough on an axis.
      format: (v: number) => lapTime(v).slice(0, -2),
    },
  }[show];

  const rows = [
    { name: "Tyres", runs: tyreRuns(race) },
    { name: "Weather", runs: weatherRuns(race), colour: "var(--pan)" },
    { name: "Pit stop", runs: markedRuns(race.pit_laps, "Pit stop"), colour: "var(--mut)" },
    { name: "Safety car", runs: markedRuns(race.safety_car_laps, "Safety car"), colour: "var(--loss)" },
  ].filter((row) => row.runs.length);

  return (
    <div style={{ minWidth: 0 }}>
      <div className="row s" style={{ gap: 20, marginBottom: 4 }}>
        <span>
          <b style={{ color: "var(--me)" }} aria-hidden>▬</b> You
        </span>
        <span>
          <b aria-hidden>▬</b> {rival.name}
        </span>
        <span className="m">
          <i className="race-others" aria-hidden /> Other cars. Pick one in the list or on the chart.
        </span>
      </div>
      <p className="r" style={{ minHeight: 48, marginBottom: 8 }} aria-live="polite">
        {lapWords(race, rival, lap)}
      </p>
      <LapChart
        title={axis.title}
        hideTitle
        laps={laps}
        lines={lines}
        height={show === "positions" ? 440 : 380}
        min={range[0]}
        max={range[1]}
        ticks={axis.ticks}
        format={axis.format}
        invert
        lap={lap}
        mark="line"
        follow
        onLap={setPointed}
        onLine={(id) => props.onRival(Number(id))}
        lapNumbers
        above={show === "gap" ? "Ahead of you" : undefined}
        below={show === "gap" ? "Behind you" : undefined}
      />
      <LapRuns title="Your race, lap by lap" laps={laps} rows={rows} lap={lap} nameRoom />
      <div className="row" style={{ marginTop: 10 }}>
        <button type="button" className="s" disabled={lap > race.laps_recorded} onClick={() => props.onOpenLap(lap)}>
          Open lap {number(lap)}
        </button>
        <span className="m s">Move over the chart, or click it and use the left and right arrow keys.</span>
      </div>
    </div>
  );
}

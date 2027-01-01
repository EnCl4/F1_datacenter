/** How the lap times go (R8.7), and below it the conditions and the car. */
import { lapTime, MISSING, number } from "../../../format";
import { damageWords } from "../../car/values";
import type { AcLap } from "../../../live/ac";
import { known } from "../../../live/types";
import { useLive } from "../common";
import { paceLaps, paceWords } from "./words";

const withUnit = (value: number | null | undefined, digits: number, unit: string) =>
  known(value) ? `${number(value, digits)} ${unit}` : MISSING;

const WIDTH = 500;
const HEIGHT = 70;
const EDGE = 8;

/** The lap times as a line; a slower lap is higher. */
function Line({ laps }: { laps: AcLap[] }) {
  const times = laps.map((l) => l.ms!);
  const quickest = Math.min(...times);
  const range = Math.max(...times) - quickest || 1;
  const x = (i: number) => EDGE + (i * (WIDTH - 2 * EDGE)) / Math.max(1, laps.length - 1);
  const y = (ms: number) => HEIGHT - EDGE - ((ms - quickest) / range) * (HEIGHT - 2 * EDGE);
  const points = times.map((ms, i) => `${x(i).toFixed(1)},${y(ms).toFixed(1)}`).join(" ");
  const said = `Lap times of ${laps.length} counting laps, from lap ${laps[0].lap} to lap ${laps.at(-1)!.lap}`;
  return (
    <>
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={said}>
        <path d={`M${EDGE} ${y(quickest)}H${WIDTH - EDGE}`} stroke="var(--mut)" strokeDasharray="4 5" />
        <polyline points={points} fill="none" stroke="var(--me)" strokeWidth="2.5" />
        {times.map((ms, i) => (
          <circle key={laps[i].lap} cx={x(i)} cy={y(ms)} r="4" fill="var(--me)" />
        ))}
      </svg>
      <p className="m note">
        Laps {laps[0].lap} to {laps.at(-1)!.lap}, higher is slower. Dashed: {lapTime(quickest)}
      </p>
    </>
  );
}

export function Pace() {
  const coach = useLive((s) => s.ac.coach);
  const all = useLive((s) => s.ac.laps);
  const car = useLive((s) => s.ac.car);
  const laps = paceLaps(all, coach);
  const damage = car?.damage?.every(known) ? damageWords(car.damage as number[]) : null;
  const values: [string, string][] = [
    ["Air", withUnit(car?.air_c, 0, "°C")],
    ["Track", withUnit(car?.track_c, 0, "°C")],
    ["Grip", withUnit(car?.grip, 0, "%")],
    ["Brake balance", withUnit(car?.bias, 1, "%")],
    ["Damage", damage ?? MISSING],
  ];
  return (
    <section className="pan ac-pace">
      <div className="l">Your pace</div>
      <div className="graph">{laps.length > 1 ? <Line laps={laps} /> : null}</div>
      <p className="pace">{paceWords(coach)}</p>
      <div className="ac-values ac-bottom">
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

/** "Tyres and brakes": the car with one value per tyre, that value lap by lap, and the circuit. */
import type { ReactNode } from "react";
import { WHEEL_NAMES, type LapCarRow, type Wheel } from "../../api";
import { LapChart } from "../../draw/LapChart";
import * as format from "../../format";
import { CarDrawing } from "../../parts/CarDrawing";
import { Head } from "../../parts/Head";
import { Toggles } from "../../parts/Toggles";
import { Around } from "./Around";
import { LapBar, LapTimes, type CarLaps } from "./common";
import {
  CORNER_NAMES,
  CORNERS,
  DAMAGE,
  damageWords,
  extremes,
  fixedSentences,
  fixedTyres,
  heat,
  list,
  metricInfo,
  metricsOf,
  notAvailable,
  perCorner,
  shareOf,
  tyreSentence,
  tyreValue,
  type Metric,
} from "./values";

interface TyresProps {
  uid: string;
  data: CarLaps;
  assettoCorsa: boolean;
  metric: Metric;
  onMetric: (metric: Metric) => void;
  tyre: Wheel;
  onTyre: (tyre: Wheel) => void;
  children: ReactNode;
}

export function Tyres({ uid, data, assettoCorsa, metric, onMetric, tyre, onTyre, children }: TyresProps) {
  const { shown, numbers, lapOf, lap, rows, choose } = data;
  const { name, unit, digits, channel } = metricInfo(metric, assettoCorsa);
  const write = (v: number) => format.number(v, digits);

  const seriesOf = (m: Metric) =>
    perCorner((w) => shown.map((row) => tyreValue(m, w, row, lapOf.get(row.lap_number))));
  const series = seriesOf(metric);
  const car = rows.find((r) => r.lap_number === lap);
  const current = perCorner((w) => tyreValue(metric, w, car, lapOf.get(lap)));
  const all = extremes(CORNERS.flatMap((w) => series[w]));
  const fixed = fixedTyres(series);

  let title: string;
  let detail: string | null;
  if (!all) {
    title = assettoCorsa ? notAvailable(metric) : `No ${name.toLowerCase()} was recorded for this drive.`;
    detail = null;
  } else if (fixed) {
    const said = fixedSentences(metric, fixed);
    title = said.title;
    const brakes = metric !== "brake" && !fixedTyres(seriesOf("brake"));
    detail = [said.detail, "There is nothing to compare lap by lap.", brakes ? "The brakes do change." : null]
      .filter(Boolean)
      .join(" ");
  } else {
    title = tyreSentence(metric, lap, current);
    detail = numbers.length > 1 ? `Over this drive: from ${write(all[0])} to ${write(all[1])} ${unit}.` : null;
  }

  const tyres = perCorner((w) => {
    const value = current[w];
    const own = extremes(series[w]);
    const range = fixed || !own || numbers.length < 2 ? null : `${write(own[0])} to ${write(own[1])} ${unit}`;
    return {
      name: WHEEL_NAMES[w],
      value: value === null ? format.MISSING : write(value),
      note: range ?? unit,
      spoken:
        `${WHEEL_NAMES[w]} tyre: ${value === null ? "no value" : `${write(value)} ${unit}`}` +
        (range ? `. Over the drive ${range}` : ""),
      colour: fixed || !all ? "var(--road)" : value === null ? "var(--line)" : heat(shareOf(value, all)),
    };
  });

  const damaged = DAMAGE.filter(([column]) => (car?.[column] ?? 0) > 0);
  const damageKnown = DAMAGE.some(([column]) => car?.[column] != null);
  const damage = damageWords(car?.car_damage);
  const changes = shown.filter((r) => r.tyre_change_in_lap).map((r) => String(r.lap_number));

  // The chosen tyre on top and thick, the rears dashed.
  const lines = CORNERS.map((w) => ({
    name: WHEEL_NAMES[w],
    values: series[w],
    colour: w === tyre ? "var(--me)" : "var(--mut)",
    width: w === tyre ? 3.5 : 1.5,
    dashed: w !== tyre && w[0] === "r",
    strong: w === tyre,
    named: true,
  })).sort((a, b) => Number(a.strong) - Number(b.strong));

  return (
    <>
      <Head title={title} sub={detail}>
        {children}
      </Head>
      <div className="car-metrics">
        <Toggles
          label="Value of the tyres"
          options={metricsOf(assettoCorsa).map((m) => [m, metricInfo(m, assettoCorsa).name] as const)}
          value={metric}
          onChange={onMetric}
        />
      </div>
      <div className="two half">
        <div>
          <LapBar data={data} />
          <CarDrawing
            title={`Your car with the ${name.toLowerCase()} of each tyre on lap ${lap}`}
            covered={assettoCorsa}
            // Without a value in the whole drive, the tyres are plain.
            tyres={assettoCorsa && !all ? undefined : tyres}
            chosen={tyre}
            onChoose={onTyre}
            damaged={damaged.map(([, part]) => part)}
          />
          {!fixed && all && (
            <div className="car-scale s m">
              <span>
                lowest {write(all[0])} {unit}
              </span>
              <span className="car-grad" style={{ background: `linear-gradient(90deg in oklab, ${heat(0)}, ${heat(1)})` }} />
              <span>
                highest {write(all[1])} {unit}
              </span>
            </div>
          )}
          {assettoCorsa && metric.startsWith("surface") && <Surface lap={lap} car={car} />}
          <p className="car-damage">
            {assettoCorsa
              ? damage
                ? `${damage} on lap ${lap}.`
                : `Damage on lap ${lap}: not available.`
              : !damageKnown
                ? `Damage on lap ${lap}: ${format.MISSING}`
                : damaged.length
                  ? `Damage on lap ${lap}, dashed on the car: ${list(damaged.map(([column, , part]) => `${part.toLowerCase()} ${format.percent(car?.[column], 0)}`))}.`
                  : `No damage on lap ${lap}.`}
          </p>
          {assettoCorsa && !all ? null : (
            <p className="m s">
              {metric === "brake"
                ? "The highest brake temperature of the lap. "
                : metric === "wear"
                  ? "Wear at the end of the lap. "
                  : "The average of the lap. "}
              {numbers.length > 1 && !fixed ? "Small numbers show the range over the drive. " : ""}
              Pick a tyre to follow it in the charts.
            </p>
          )}
        </div>
        <div>
          {!fixed && all && (
            <LapChart
              title={`${name}, lap by lap`}
              value={`${WHEEL_NAMES[tyre]}: ${current[tyre] === null ? format.MISSING : `${write(current[tyre])} ${unit}`}`}
              laps={numbers}
              lines={lines}
              height={230}
              format={write}
              lap={lap}
              onLap={choose}
              nameRoom
            />
          )}
          <LapTimes data={data} nameRoom={!fixed && !!all} />
          {changes.length > 0 && (
            <p className="m s">
              Tyres were changed on {changes.length > 1 ? "laps" : "lap"} {list(changes)}. On such a lap,
              temperatures and pressure are those of the old set.
            </p>
          )}
        </div>
      </div>
      {!fixed && all && channel && (
        <Around uid={uid} lap={lap} assettoCorsa={assettoCorsa} metric={metric} tyre={tyre} />
      )}
    </>
  );
}

/** The three parts of the surface side by side: together they show how a tyre leans. */
function Surface({ lap, car }: { lap: number; car: LapCarRow | undefined }) {
  const parts = ["surface_in", "surface", "surface_out"] as const;
  if (!CORNERS.some((w) => parts.some((part) => tyreValue(part, w, car, undefined) !== null))) return null;
  return (
    <table className="tight s">
      <caption className="m">Surface temperature on lap {lap}, °C, the average of the lap</caption>
      <thead>
        <tr>
          <th scope="col">Tyre</th>
          <th scope="col" className="n">
            Inner
          </th>
          <th scope="col" className="n">
            Middle
          </th>
          <th scope="col" className="n">
            Outer
          </th>
        </tr>
      </thead>
      <tbody>
        {CORNERS.map((w) => (
          <tr key={w}>
            <th scope="row">{CORNER_NAMES[w]}</th>
            {parts.map((part) => (
              <td key={part} className="n r">
                {format.number(tyreValue(part, w, car, undefined))}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

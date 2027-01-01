/** The temperature or pressure of one tyre around the circuit, on the chosen lap (R8.3). */
import { useMemo } from "react";
import { ask, useAnswer, type LapTrace, type Wheel, type ZonesResult } from "../../api";
import { Chart } from "../../draw/Chart";
import { CircuitMap } from "../../draw/Map";
import * as format from "../../format";
import { Shown } from "../../parts/Shown";
import { CORNER_NAMES, extremes, heat, heatRuns, metricInfo, peakMetre, zoneAt, type Metric } from "./values";

interface AroundProps {
  uid: string;
  lap: number;
  assettoCorsa: boolean;
  metric: Metric;
  tyre: Wheel;
}

export function Around(props: AroundProps) {
  const trace = useAnswer(ask.trace({ session_uid: props.uid, lap_number: props.lap }));
  const zones = useAnswer(ask.zones(props.uid));
  return (
    <section className="rule car-around">
      <Shown answer={trace}>{(data) => <Drawn {...props} trace={data} zones={zones.data} />}</Shown>
    </section>
  );
}

function Drawn({
  lap,
  assettoCorsa,
  metric,
  tyre,
  trace,
  zones,
}: AroundProps & { trace: LapTrace; zones: ZonesResult | null }) {
  const info = metricInfo(metric, assettoCorsa);
  const { unit, digits, channel } = info;
  // Along the lap it is the temperature of the moment, not the lap's peak.
  const name = metric === "brake" ? "Brake temperature" : info.name;
  const channels = trace.channels;
  const metres = channels.distance_m;
  const values = channel ? channels[`${channel}_${tyre}`] : undefined;
  const other = (tyre[0] + (tyre[1] === "l" ? "r" : "l")) as Wheel;
  const beside = channel ? channels[`${channel}_${other}`] : undefined;
  const range = values ? extremes(values) : null;
  const last = metres[metres.length - 1] ?? 0;
  const whole = useMemo(() => [0, last] as const, [last]);
  const tints = useMemo(
    () => (values && range ? heatRuns(metres, values, range) : []),
    // `range` comes from `values`.
    [metres, values],
  );
  const tyreName = CORNER_NAMES[tyre].toLowerCase();
  const thing = metric === "brake" ? `${tyreName} brake` : `${tyreName} tyre`;
  const write = (v: number) => format.number(v, digits);

  if (!values || !range) {
    return <p className="m">Lap {lap} has no {name.toLowerCase()} around the circuit.</p>;
  }
  if (write(range[0]) === write(range[1])) {
    return (
      <p className="m">
        The {thing} stayed at {write(range[0])} {unit} all around lap {lap}.
      </p>
    );
  }
  const peak = peakMetre(metres, values);
  const zone = peak === null ? null : zoneAt(zones?.zones ?? [], peak);
  const top = metric === "pressure" ? `${tyreName} pressure is highest` : `${thing} is hottest`;
  const where = zone === null ? `at ${format.metres(peak)}` : `near zone ${zone}`;
  const [low, high] = metric === "pressure" ? ["lower", "higher"] : ["cooler", "hotter"];
  return (
    <>
      <h2>
        Around lap {lap}: {top} {where}
      </h2>
      <p className="m s">
        {name}: from {write(range[0])} to {write(range[1])} {unit} during the lap.
      </p>
      <div className="two car-gap">
        <div>
          <CircuitMap
            title={`Circuit of lap ${lap}. The colour shows the ${name.toLowerCase()} of the ${thing}, from ${write(range[0])} to ${write(range[1])} ${unit}.`}
            metres={metres}
            x={channels.x}
            z={channels.z}
            range={whole}
            last={last}
            height={320}
            tints={tints}
            zones={zones?.zones}
          />
          <div className="car-scale s m">
            <span>
              {low} {write(range[0])} {unit}
            </span>
            <span className="car-grad" style={{ background: `linear-gradient(90deg in oklab, ${heat(0)}, ${heat(1)})` }} />
            <span>
              {high} {write(range[1])} {unit}
            </span>
          </div>
        </div>
        <div>
          <Chart
            title={name}
            unit={unit}
            x={metres}
            range={whole}
            height={190}
            lines={[
              { name: CORNER_NAMES[tyre], values, colour: "var(--me)" },
              ...(beside ? [{ name: CORNER_NAMES[other], values: beside, colour: "var(--ref)", dashed: true }] : []),
            ]}
            format={write}
            zones={zones?.zones}
            zoneNumbers
          />
          <Chart
            title="Speed"
            unit="km/h"
            x={metres}
            range={whole}
            height={90}
            lines={[{ values: channels.speed_kph, colour: "var(--ink)" }]}
            zones={zones?.zones}
          />
        </div>
      </div>
    </>
  );
}

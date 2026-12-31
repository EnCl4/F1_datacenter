import { useState } from "react";
import { WHEEL_NAMES, WHEELS, type ChannelKey, type LapTrace, type Wheel } from "../../api";
import { Chart, type ChartProps } from "../../draw/Chart";
import type { Values } from "../../draw/scale";
import { celsius, isAssettoCorsa, number, signed } from "../../format";
import { Toggles } from "../../parts/Toggles";
import { hasValues, onlyValue, type Name } from "./choices";
import { bothLines, type Shared } from "./WholeLap";

interface Spec extends Partial<Pick<ChartProps, "unit" | "format" | "formatValue" | "min" | "max" | "ticks" | "invert">> {
  title: string;
  channel: ChannelKey;
  /** From the value in the trace to the one shown. */
  times?: number;
  /** Marks zero between the lowest and the highest value of the lap. */
  zero?: boolean;
  /** Said instead of an empty chart. */
  missing: string;
}

const NOT_RECORDED = "The recording of this lap doesn't have it.";
const side = (value: number, text: string, right: boolean) =>
  Number(number(Math.abs(value), 1)) === 0 ? text : `${text} ${right ? "right" : "left"}`;

// Measured on real laps: steering is above zero in turns to the right, and the sideways force
// is above zero in turns to the left. Both charts show a turn to the right upwards.
const SPECS: readonly Spec[] = [
  {
    title: "Steering, right up and left down",
    channel: "steer",
    times: 100,
    min: -100,
    max: 100,
    ticks: [-100, 0, 100],
    format: (v) => `${number(Math.abs(v))}%`,
    formatValue: (v) => side(v, `${number(Math.abs(v))}%`, v > 0),
    missing: NOT_RECORDED,
  },
  { title: "Gear", channel: "gear", min: 0, max: 8, ticks: [0, 4, 8], missing: NOT_RECORDED },
  { title: "Engine speed", channel: "rpm", unit: "rpm", missing: NOT_RECORDED },
  {
    title: "Cornering force, right turns up and left turns down",
    channel: "g_lat",
    invert: true,
    zero: true,
    format: (v) => number(Math.abs(v), 1),
    formatValue: (v) => side(v, `${number(Math.abs(v), 1)} g`, v < 0),
    missing: NOT_RECORDED,
  },
  {
    title: "Speeding up and slowing down",
    channel: "g_lon",
    unit: "g",
    zero: true,
    format: (v) => signed(v, 1),
    missing: NOT_RECORDED,
  },
];

const GAP: Spec = {
  title: "Gap to the car ahead",
  channel: "gap_ahead_ms",
  times: 0.001,
  unit: "s",
  format: (v) => number(v, 2),
  missing: "The game gave no gap to a car ahead on this lap.",
};

/** The charts that are looked at less often. */
export function MoreCharts(
  props: Shared & { lap: LapTrace; reference: LapTrace | null; name: Name | null },
) {
  const [wheel, setWheel] = useState<Wheel>("fl");
  const wheels = (
    <Toggles
      label="Wheel"
      small
      options={WHEELS.map((w) => [w, WHEEL_NAMES[w]] as const)}
      value={wheel}
      onChange={setWheel}
    />
  );
  // Assetto Corsa gives the surface in three parts, and no gap to another car.
  const assettoCorsa = isAssettoCorsa(props.lap.game);
  const temperatures = [
    { what: "tyre", title: assettoCorsa ? "Middle tyre surface" : "Tyre surface", prefix: "tyre_surface" },
    { what: "brake", title: "Brake", prefix: "brake" },
  ] as const;
  const traces = [props.lap, ...(props.reference ? [props.reference] : [])];
  const kept = temperatures.map(({ prefix }) => {
    const all = traces.flatMap((trace) => WHEELS.map((w) => trace.channels[`${prefix}_${w}`]));
    return hasValues(all) ? onlyValue(all) : undefined;
  });
  return (
    <>
      {SPECS.map((spec) => (
        <Channel key={spec.channel} {...props} spec={spec} />
      ))}
      {kept.some((value) => value === null) ? wheels : null}
      {temperatures.map(({ what, title, prefix }, i) =>
        kept[i] === undefined ? (
          <Said
            key={what}
            title={`${title} temperature`}
            text={assettoCorsa ? "Not available for this car." : NOT_RECORDED}
          />
        ) : kept[i] !== null ? (
          <Said
            key={what}
            title={`${title} temperature`}
            text={`The game kept every ${what} at ${celsius(kept[i])} on ${props.reference ? "these laps" : "this lap"}.`}
          />
        ) : (
          <Channel
            key={what}
            {...props}
            spec={{
              title: `${title} temperature, ${WHEEL_NAMES[wheel].toLowerCase()}`,
              channel: `${prefix}_${wheel}`,
              unit: "°C",
              missing: NOT_RECORDED,
            }}
          />
        ),
      )}
      {assettoCorsa ? null : <Channel {...props} spec={GAP} />}
    </>
  );
}

const Said = ({ title, text }: { title: string; text: string }) => (
  <div>
    <h3>{title}</h3>
    <p className="m">{text}</p>
  </div>
);

function Channel({
  spec,
  lap,
  reference,
  name,
  ...shared
}: Shared & { spec: Spec; lap: LapTrace; reference: LapTrace | null; name: Name | null }) {
  const { title, channel, times = 1, zero, missing, ...look } = spec;
  const read = (trace: LapTrace): Values | undefined => {
    const values = trace.channels[channel];
    return times === 1 ? values : values?.map((v) => (v == null ? null : v * times));
  };
  const lines = bothLines(lap, reference, name?.short, read);
  const columns = lines.map((line) => line.values);
  if (!hasValues(columns)) return <Said title={title} text={missing} />;
  const only = onlyValue(columns);
  if (only !== null) {
    const value = (look.formatValue ?? look.format ?? number)(only) + (look.unit ? ` ${look.unit}` : "");
    return <Said title={title} text={`${value}, without any change.`} />;
  }
  if (zero) {
    const known = columns.flatMap((column) => column.filter((v): v is number => v != null));
    const [low, high] = [known.reduce((a, b) => Math.min(a, b), 0), known.reduce((a, b) => Math.max(a, b), 0)];
    Object.assign(look, { min: low, max: high, ticks: [0, low, high] });
  }
  return <Chart {...shared} {...look} title={title} lines={lines} x={lap.channels.distance_m} height={100} />;
}

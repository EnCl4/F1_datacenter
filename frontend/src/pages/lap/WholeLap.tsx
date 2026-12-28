import { useMemo, useState } from "react";
import type { ParamChanges } from "../../address";
import type { ExcursionRow, LapTrace } from "../../calls";
import { Chart, type ChartLine, type ChartProps } from "../../draw/Chart";
import { brakingAndThrottle, lostAndGained } from "../../draw/geometry";
import { CircuitMap } from "../../draw/Map";
import type { Range, Values } from "../../draw/scale";
import * as format from "../../format";
import { changeIn, direction, inPart, isPart } from "./choices";
import type { ViewProps } from "./Drawn";
import { MoreCharts } from "./MoreCharts";
import { ZoneList } from "./ZoneList";

/** The same for every chart by distance on this page. */
export type Shared = Pick<ChartProps, "range" | "zones" | "onSelect" | "onWhole">;

/** Your line on top, and the reference dashed under it. */
export function bothLines(
  lap: LapTrace,
  reference: LapTrace | null,
  name: string | undefined,
  values: (trace: LapTrace) => Values | undefined,
): ChartLine[] {
  const mine: ChartLine = { values: values(lap) ?? [], colour: "var(--me)", name: name && "You" };
  if (!reference) return [mine];
  const x = reference.channels.distance_m;
  return [mine, { values: values(reference) ?? [], x, colour: "var(--ref)", name, dashed: true }];
}

/** Throttle and brake go from 0 to 1 in a trace. */
const percent = (values: Values) => values.map((v) => (v == null ? null : v * 100));

/** Throttle up and brake down, filled for the lap and dashed for the reference. */
export function Pedals({ lap, reference, height, ...shared }: Shared & { lap: LapTrace; reference: LapTrace | null; height: number }) {
  const lines = useMemo(() => {
    const { throttle, brake } = lap.channels;
    const all: ChartLine[] = [
      { values: percent(throttle), colour: "var(--gain)", name: "Throttle", filled: true },
      { values: percent(brake), colour: "var(--loss)", name: "Brake", filled: true, down: true },
    ];
    if (reference) {
      const { distance_m: x, throttle: up, brake: down } = reference.channels;
      all.push({ values: percent(up), x, colour: "var(--ref)", dashed: true, width: 1.5 });
      all.push({ values: percent(down), x, colour: "var(--ref)", dashed: true, width: 1.5, down: true });
    }
    return all;
  }, [lap, reference]);
  return (
    <Chart
      {...shared}
      title="Throttle up, brake down"
      lines={lines}
      x={lap.channels.distance_m}
      min={-100}
      max={100}
      ticks={[]}
      height={height}
      unit="%"
    />
  );
}

export function WholeLap(
  props: ViewProps & { range: Range; last: number; setParams: (changes: ParamChanges) => void },
) {
  const { shown, rows, name, onZone, range, last, setParams } = props;
  const { lap, reference, gap, offTrack } = shown;
  const { distance_m: metres, time_ms, brake, throttle } = lap.channels;
  // The reference is always a whole lap, so its way shows the circuit to the end.
  const way = (reference ?? lap).channels;
  const [flat, setFlat] = useState(false);
  const [more, setMore] = useState(false);

  const parts = useMemo(
    () => (gap ? lostAndGained(gap.distance_m, gap.gap_ms) : brakingAndThrottle(metres, brake, throttle)),
    [gap, metres, brake, throttle],
  );
  const mapZones = useMemo(() => {
    // An unfinished lap alone has no place for the zones after its end.
    const driven = rows.filter((row) => row.slowest_m <= (way.distance_m.at(-1) ?? 0));
    return driven.map((row) => ({
      ...row,
      value: gap && direction(row.mine?.loss_ms) ? row.mine!.loss_ms : null,
      text: gap ? format.zoneDiff(row.mine?.loss_ms, "") : format.number(row.mine?.slowest_kph),
    }));
  }, [rows, gap, way]);

  const part = isPart(range, last);
  const inside = inPart(rows, range);
  const whole = () => setParams({ from: null, to: null });
  const shared: Shared = {
    range,
    zones: rows,
    onSelect: (from, to) => setParams({ from, to }),
    onWhole: whole,
  };
  const hint = part ? "Double-click to see the whole lap" : "Drag to select a part";

  const list = !rows.length ? (
    <p className="m">No lap at this circuit can show where the braking zones are yet.</p>
  ) : !inside.length ? (
    <p className="m">No braking zone in this part.</p>
  ) : !inside[0].mine ? (
    <p className="m">Only finished laps have times and speeds for each braking zone.</p>
  ) : (
    <ZoneList rows={inside} name={name} onZone={onZone} />
  );

  return (
    <div className={flat ? "two flat" : "two"}>
      <div>
        {part ? (
          <div className="row" style={{ marginBottom: 8, justifyContent: "space-between" }}>
            <span>
              <b className="r">
                {gap
                  ? `${format.signedSeconds(changeIn(gap.distance_m, gap.gap_ms, range), 2)} s`
                  : `${format.seconds(changeIn(metres, time_ms, range))} s`}
              </b>{" "}
              in this part: {range[0]} to {format.metres(range[1])}
              {inside.length ? `, zone${inside.length > 1 ? "s" : ""} ${inside.map((row) => row.number).join(", ")}` : ""}
            </span>
            <button type="button" className="s" onClick={whole}>
              Show the whole lap
            </button>
          </div>
        ) : null}
        <CircuitMap
          title={
            gap
              ? "Circuit. Thick where this lap loses time, thin where it gains time."
              : "Circuit. Thick where you brake, thin where you use full throttle."
          }
          metres={way.distance_m}
          x={way.x}
          z={way.z}
          range={range}
          last={last}
          height={flat ? 230 : Math.min(440, Math.max(300, window.innerHeight - 300))}
          parts={parts}
          zones={mapZones}
          onZone={onZone}
          offTrack={offTrack}
          flat={flat}
        />
        <div className="row s m" style={{ gap: "8px 16px", marginTop: 8 }}>
          <button type="button" className="s" onClick={() => setFlat(!flat)}>
            {flat ? "Roll it back up" : "Unroll the lap"}
          </button>
          <span>
            <b className="num3">Thick</b> {gap ? "loses time" : "braking"}
          </span>
          <span>
            <b className="good">Thin</b> {gap ? "gains time" : "full throttle"}
          </span>
          {gap ? <span>Grey is equal</span> : null}
        </div>
        <OffTrack places={offTrack} />
        {flat ? null : <div style={{ marginTop: 20 }}>{list}</div>}
      </div>

      <div className="lap-charts">
        {gap ? <Difference gap={gap} name={name!.short} hint={hint} {...shared} /> : null}
        <Chart
          {...shared}
          title="Speed"
          lines={bothLines(lap, reference, name?.short, (trace) => trace.channels.speed_kph)}
          x={metres}
          height={gap ? 220 : 320}
          unit="km/h"
          zoneNumbers={!gap}
          hint={gap ? undefined : hint}
        />
        <Pedals lap={lap} reference={reference} height={76} {...shared} />
        {more ? <MoreCharts lap={lap} reference={reference} name={name} {...shared} /> : null}
        <div>
          <button type="button" className="s" aria-expanded={more} onClick={() => setMore(!more)}>
            {more ? "Fewer charts" : "More charts"}
          </button>
        </div>
      </div>
      {flat ? <div>{list}</div> : null}
    </div>
  );
}

/** The running difference, drawn downwards while the lap is behind. */
function Difference({ gap, name, hint, ...shared }: Shared & { gap: { distance_m: number[]; gap_ms: Values }; name: string; hint: string }) {
  const [low, high] = useMemo(() => {
    let [least, most] = [-50, 100];
    for (const value of gap.gap_ms) {
      if (value == null) continue;
      least = Math.min(least, value);
      most = Math.max(most, value);
    }
    return [least, most];
  }, [gap]);
  return (
    <Chart
      {...shared}
      title={`Time against ${name[0].toLowerCase()}${name.slice(1)}`}
      lines={[{ values: gap.gap_ms, colour: "var(--ink)" }]}
      x={gap.distance_m}
      height={170}
      fill="lost"
      invert
      min={low}
      max={high}
      ticks={low < -50 ? [0, low, high] : [0, high]}
      format={(ms) => format.signedSeconds(ms, 2)}
      unit="s"
      zoneNumbers
      hint={hint}
    />
  );
}

/** The crosses of the map in words, also for those who can't point at them. */
function OffTrack({ places }: { places: ExcursionRow[] }) {
  if (!places.length) return null;
  const wheels = (text: string) => (text.split(",").length > 1 ? "Wheels" : "A wheel");
  return (
    <p className="m s" style={{ marginTop: 8 }}>
      <b>✕</b>{" "}
      {places
        .map(
          (p, i) =>
            `${i ? wheels(p.wheels).toLowerCase() : wheels(p.wheels)} left the track at ${format.metres(p.start_m)}, for ${format.metres(Math.max(1, p.length_m))} on ${p.surface.replace(/,/g, " and ")}`,
        )
        .join("; ")}
      .
    </p>
  );
}

import { useEffect, useMemo, useRef } from "react";
import type { LapTrace, ZoneValues } from "../../calls";
import { Chart } from "../../draw/Chart";
import { cursor } from "../../draw/cursor";
import type { Range } from "../../draw/scale";
import * as format from "../../format";
import { byLoss, closeUp, direction, minus, type Name, type ZoneRow } from "./choices";
import { CloseUp } from "./CloseUp";
import type { ViewProps } from "./Drawn";
import { bothLines, Pedals } from "./WholeLap";

/** One braking zone closely, and the row of all zones to choose from. */
export function Zones({
  shown,
  rows,
  name,
  onZone,
  zone,
  onWatch,
}: ViewProps & { zone: ZoneRow | null; onWatch: () => void }) {
  const { lap, reference, zones } = shown;
  const chosen = useRef<HTMLButtonElement>(null);
  // The row or the number that opened this view is gone: the focus goes on from here.
  useEffect(() => {
    if (document.activeElement === document.body) chosen.current?.focus({ preventScroll: true });
  }, []);

  const slowest = zone?.slowest_m;
  useEffect(() => {
    if (slowest !== undefined) cursor.set(slowest);
  }, [slowest]);

  const [from, to] = zone ? closeUp(zone) : [0, 0];
  const range = useMemo<Range>(() => [from, to], [from, to]);
  if (!zone) {
    return <p className="m">No lap at this circuit can show where the braking zones are yet.</p>;
  }

  const its = zones.reference_zones.find((values) => values.number === zone.number);
  const order = name ? byLoss(rows) : rows;
  const next = order[order.indexOf(zone) + 1];
  const nextText = name
    ? next ? "Next biggest loss" : "Back to the biggest"
    : next ? "Next zone" : "Back to zone 1";
  const shared = { range, zones: rows };

  return (
    <>
      <div className="row lap-rail" role="group" aria-label="Braking zone">
        {rows.map((row) => (
          <button
            key={row.number}
            ref={row === zone ? chosen : undefined}
            type="button"
            aria-pressed={row === zone}
            onClick={() => onZone(row.number)}
          >
            <span className="lap-hidden">Zone </span>
            <b>{row.number}</b>
            <span className="s">
              {name ? format.zoneDiff(row.mine?.loss_ms, "") : speed(row.mine?.slowest_kph)}
            </span>
          </button>
        ))}
      </div>
      <div className="two half">
        <div>
          <h2 className="big">
            Zone {zone.number}
            {heading(zone, name)}
          </h2>
          <p className="lap-why">{sentence(zone, name)}</p>
          <CloseUp
            lap={lap}
            range={range}
            mine={zone.mine}
            its={reference ? its : undefined}
            name={name?.short}
          />
          <p className="m s" style={{ marginTop: 6 }}>
            Circles mark the slowest point. Positions are metres from the start line.
          </p>
        </div>
        <div className="lap-charts">
          <Chart
            {...shared}
            title="Speed"
            lines={bothLines(lap, reference, name?.short, (trace) => trace.channels.speed_kph)}
            x={lap.channels.distance_m}
            height={210}
            unit="km/h"
          />
          {reference && name ? (
            <SpeedDifference lap={lap} reference={reference} name={name} {...shared} />
          ) : (
            <Pedals lap={lap} reference={null} height={110} {...shared} />
          )}
          <Values mine={zone.mine} its={its} name={name} />
          <div className="row" style={{ justifyContent: "end" }}>
            <button type="button" onClick={onWatch}>
              Watch it
            </button>
            {order.length > 1 ? (
              <button type="button" className="go" onClick={() => onZone((next ?? order[0]).number)}>
                {nextText}
              </button>
            ) : null}
          </div>
        </div>
      </div>
    </>
  );
}

const speed = (kph: number | null | undefined) => (kph == null ? format.MISSING : `${format.number(kph)} km/h`);

function heading({ mine }: ZoneRow, name: Name | null): string {
  if (!mine) return "";
  if (!name) return mine.slowest_kph === null ? "" : `: ${speed(mine.slowest_kph)} at the slowest point`;
  if (mine.loss_ms === null) return "";
  const way = direction(mine.loss_ms);
  return way === 0 ? ": equal" : `: ${way > 0 ? "lost" : "gained"} ${format.seconds(mine.loss_ms)} s`;
}

function sentence({ mine }: ZoneRow, name: Name | null): string {
  if (!mine) return "Only finished laps have times and speeds for each braking zone.";
  if (name) return mine.sentence ?? "Part of the data is missing here, so there is nothing sure to say.";
  const { brake_start_m: brakes, slowest_at_m: slowest } = mine;
  if (brakes === null) return "No braking point: the brake was already on, or was hardly used.";
  return slowest === null
    ? ""
    : `You brake for ${format.metres(Math.max(0, slowest - brakes))} before the slowest point.`;
}

/** How much faster you were at each metre, upwards when you were. */
function SpeedDifference({
  lap,
  reference,
  name,
  range,
  zones,
}: {
  lap: LapTrace;
  reference: LapTrace;
  name: Name;
  range: Range;
  zones: ZoneRow[];
}) {
  const { distance_m: x, speed_kph } = lap.channels;
  const [values, most] = useMemo(() => {
    const other = reference.channels;
    const all = minus({ metres: x, values: speed_kph }, { metres: other.distance_m, values: other.speed_kph });
    const here = all.filter((v, row) => v !== null && x[row] >= range[0] && x[row] <= range[1]) as number[];
    return [all, Math.max(5, ...here.map(Math.abs))];
  }, [x, speed_kph, reference, range]);
  return (
    <Chart
      title={`Your speed minus ${name.long.replace(/^your /, "")}`}
      lines={[{ values, colour: "var(--ink)" }]}
      x={x}
      range={range}
      zones={zones}
      height={110}
      fill="gained"
      min={-most}
      max={most}
      ticks={[most, 0, -most]}
      format={(kph) => format.signed(kph)}
      unit="km/h"
    />
  );
}

/** The four measured values of a zone (R6.2). */
function Values({ mine, its, name }: { mine: ZoneValues | undefined; its: ZoneValues | undefined; name: Name | null }) {
  const rows = [
    ["Braking starts at", "brake_start_m", "m"],
    ["Slowest speed", "slowest_kph", "km/h"],
    ["Full throttle from", "full_throttle_m", "m"],
    ["Speed 100 m later", "later_kph", "km/h"],
  ] as const;
  const write = (value: number | null | undefined, unit: string) =>
    value == null ? format.MISSING : `${format.number(value)} ${unit}`;
  const difference = (a: number | null | undefined, b: number | null | undefined, unit: string) => {
    if (a == null || b == null) return format.MISSING;
    return a === b ? "same" : `${format.signed(a - b)} ${unit}`;
  };
  return (
    <div>
      <table>
        <thead>
          <tr>
            <th>
              <span className="lap-hidden">Value</span>
            </th>
            <th className="n">{name ? "You" : "This lap"}</th>
            {name ? <th className="n">{name.short}</th> : null}
            {name ? <th className="n">Difference</th> : null}
          </tr>
        </thead>
        <tbody>
          {rows.map(([label, key, unit]) => (
            <tr key={key}>
              <td>{label}</td>
              <td className="n r">{write(mine?.[key], unit)}</td>
              {name ? <td className="n r">{write(its?.[key], unit)}</td> : null}
              {name ? <td className="n r">{difference(mine?.[key], its?.[key], unit)}</td> : null}
            </tr>
          ))}
        </tbody>
      </table>
      {name && (mine?.brake_start_m === null || its?.brake_start_m === null) ? (
        <p className="m s" style={{ marginTop: 6 }}>
          No braking point means that the brake was already on, or was hardly used.
        </p>
      ) : null}
    </div>
  );
}

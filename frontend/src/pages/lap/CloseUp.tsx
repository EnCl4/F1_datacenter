import { useLayoutEffect, useMemo, useRef } from "react";
import type { LapTrace, ZoneValues } from "../../calls";
import { FONT, useWidth } from "../../draw/base";
import { cursor } from "../../draw/cursor";
import { boxOf, fit, makeRoad, toPixels, unroll, type Shape } from "../../draw/geometry";
import { clamp, type Range } from "../../draw/scale";

const HEIGHT = 340;
/** Metres of road drawn before and after the zone, to run out of the picture. */
const BEYOND = 480;

interface CloseUpProps {
  lap: LapTrace;
  range: Range;
  mine: ZoneValues | undefined;
  its: ZoneValues | undefined;
  /** What the reference is called: "Best lap". */
  name: string | undefined;
}

/** The road of one zone, north up, with the braking points and the slowest points. */
export function CloseUp({ lap, range, mine, its, name }: CloseUpProps) {
  const [host, width] = useWidth();
  const dot = useRef<SVGCircleElement>(null);
  const { distance_m, x, z } = lap.channels;
  const road = useMemo(() => makeRoad(distance_m, x, z), [distance_m, x, z]);
  const view = useMemo(() => {
    if (!road || !width) return null;
    const shape = unroll(road, 0);
    const box = boxOf(shape, range);
    if (!Number.isFinite(box[0])) return null; // an unfinished lap that ends before this zone
    const place = fit(box, width, HEIGHT, { left: 75, right: 75, y: 45 });
    return { pixels: toPixels(shape, place), wide: Math.max(22, 14 * place.perMetre) };
  }, [road, width, range]);

  useLayoutEffect(() => {
    if (!view || !road) return;
    const { x: xs, y: ys } = view.pixels;
    return cursor.on((metre) => {
      const at = Math.round(clamp(metre, range[0], range[1]));
      const known = at < road.count && !road.missing[at];
      dot.current?.setAttribute("display", known ? "inline" : "none");
      dot.current?.setAttribute("cx", String(xs[at]));
      dot.current?.setAttribute("cy", String(ys[at]));
    });
  }, [view, road, range]);

  if (!road) return <div ref={host} />;
  const known = (metre: number | null | undefined): metre is number =>
    metre != null && metre < road.count && !road.missing[Math.round(metre)];

  let d = "";
  if (view) {
    let pen = false;
    const end = Math.min(road.count - 1, range[1] + BEYOND);
    for (let i = Math.max(0, range[0] - BEYOND); i <= end; i += 2) {
      if (road.missing[i]) pen = false;
      else {
        d += `${pen ? "L" : "M"}${view.pixels.x[i].toFixed(1)} ${view.pixels.y[i].toFixed(1)}`;
        pen = true;
      }
    }
  }
  const circle = (metre: number, look: { fill: string; stroke: string }) => {
    const at = Math.round(metre);
    return <circle cx={view!.pixels.x[at]} cy={view!.pixels.y[at]} r={8} strokeWidth={3} {...look} />;
  };
  return (
    <div ref={host}>
      {!view ? (
        <div style={{ height: width && !view ? 0 : HEIGHT }} />
      ) : (
        <svg
          width={width}
          height={HEIGHT}
          role="img"
          aria-label="Close-up of the zone with the braking points and the slowest points"
          style={{ background: "var(--pan)", overflow: "hidden" }}
        >
          <path d={d} fill="none" stroke="var(--road)" strokeWidth={view.wide} strokeLinejoin="round" />
          <path d={d} fill="none" stroke="var(--pan)" strokeWidth={2} strokeDasharray="2 12" />
          {known(its?.slowest_at_m) && circle(its!.slowest_at_m!, { fill: "var(--pan)", stroke: "var(--ref)" })}
          {known(mine?.slowest_at_m) && circle(mine!.slowest_at_m!, { fill: "var(--me)", stroke: "var(--me)" })}
          {known(its?.brake_start_m) && (
            <Mark
              pixels={view.pixels}
              at={its!.brake_start_m!}
              side={-1}
              wide={view.wide}
              width={width}
              colour="var(--ref)"
              text={`${name} brakes`}
              dashed
            />
          )}
          {known(mine?.brake_start_m) && (
            <Mark
              pixels={view.pixels}
              at={mine!.brake_start_m!}
              side={1}
              wide={view.wide}
              width={width}
              colour="var(--me)"
              text="You brake"
            />
          )}
          <circle ref={dot} r={5} fill="var(--ink)" stroke="var(--pan)" strokeWidth={1.5} />
        </svg>
      )}
    </div>
  );
}

/** A line across the edge of the road with its text: yours on one side, the reference's on the other. */
function Mark(props: {
  pixels: Shape;
  at: number;
  side: 1 | -1;
  wide: number;
  width: number;
  colour: string;
  text: string;
  dashed?: boolean;
}) {
  const { pixels, side, wide, width, colour, text, dashed } = props;
  const { x, y } = pixels;
  const at = Math.round(props.at);
  const [before, after] = [Math.max(0, at - 5), Math.min(x.length - 1, at + 5)];
  const [dx, dy] = [x[after] - x[before], y[after] - y[before]];
  const long = Math.hypot(dx, dy) || 1;
  const [ux, uy] = [(-dy / long) * side, (dx / long) * side];
  const point = (away: number) => [x[at] + ux * (wide / 2 + away), y[at] + uy * (wide / 2 + away)];
  const [x1, y1] = point(0);
  const [x2, y2] = point(26);
  const [tx, ty] = point(36);
  const anchor = ux < -0.35 ? "end" : ux > 0.35 ? "start" : "middle";
  // About 7 px a letter. The text stays inside, on whichever side of its place it is.
  const letters = text.length * 7;
  const left = { end: letters, start: 0, middle: letters / 2 }[anchor] + 6;
  return (
    <g>
      <line x1={x1} y1={y1} x2={x2} y2={y2} stroke={colour} strokeWidth={4} strokeDasharray={dashed ? "5 4" : undefined} />
      <text
        x={clamp(tx, left, width - (letters - left + 12))}
        y={clamp(ty + 5, 16, HEIGHT - 6)}
        textAnchor={anchor}
        style={{ font: `400 14px ${FONT}`, stroke: "var(--pan)", strokeWidth: 4, paintOrder: "stroke" }}
      >
        {text}
      </text>
    </g>
  );
}

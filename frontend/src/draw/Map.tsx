import { useLayoutEffect, useMemo, useRef, type RefObject } from "react";
import { calm, FONT, placeIn, useCursorWithin, useWidth } from "./base";
import { cursor } from "./cursor";
import {
  between, boxOf, fit, makeRoad, nearestMetre, outlinePath, placeNumbers, roomFor, sameRoad, slowBothEnds, slowEnd,
  toPixels, unroll,
  type Box, type Offset, type Part, type Points, type Road, type Shape, type Zone,
} from "./geometry";
import { clamp, spread, type Range, type Values } from "./scale";

export interface MapZone extends Zone {
  /** What the button of its number says to screen readers. Default: "Open zone 3". */
  name?: string;
  /** Unrolled: a bar, down for time lost (plus) and up for time gained (minus). */
  value?: number | null;
  /** Unrolled: the text at the bar, or under the road without one. */
  text?: string;
}

export interface CircuitMapProps {
  /** The name for screen readers. Say what thick and thin mean. */
  title: string;
  /** `distance_m`, `x` and `z` of the lap whose way is drawn. */
  metres: Values;
  x: Values;
  z: Values;
  /** The metres to show, the same as in the charts, and the last metre of the whole lap. */
  range: Range;
  last: number;
  height?: number;
  /** From `lostAndGained` or `brakingAndThrottle`. */
  parts?: readonly Part[];
  /** Stretches in any colour, for a value around the circuit. They lie under `parts`. */
  tints?: readonly { from: number; to: number; colour: string }[];
  zones?: readonly MapZone[];
  onZone?: (number: number) => void;
  /** Places where a wheel left the track, as `/excursions` sends them. */
  offTrack?: readonly { start_m: number; length_m: number }[];
  /** Unrolled into a straight line, with the same x as the charts below. */
  flat?: boolean;
}

const ROAD = 9;
const WIDTHS = { loss: 13, gain: 5 };
const FADED = 0.35;
const TIME = 600;
const SIGN = 14;

/** What is on the screen now, also in the middle of a movement. */
interface Now {
  road: Road;
  flat: number;
  /** 0 for the whole lap, 1 when a part of it is selected. */
  selected: number;
  range: Range;
  box: Box;
  pixels: Shape;
  offsets: Map<number, Offset>;
}

interface Movement {
  from: Now;
  /** Unrolling changes the shape, so the box to start from has to be found again. */
  unrolls: boolean;
  start: number | null;
}

const set = (element: Element | null | undefined, values: Record<string, string | number>) => {
  if (element) for (const key in values) element.setAttribute(key, String(values[key]));
};

/**
 * The circuit, north up. Selecting a part or unrolling moves it in 0.6 s (design 5.4).
 * Without any place in the lap, nothing is drawn.
 */
export function CircuitMap(props: CircuitMapProps) {
  const { title, metres, x, z, range, last, height = 440, flat, onZone } = props;
  const { parts = [], tints = [], zones = [], offTrack = [] } = props;
  const [host, width] = useWidth();
  const road = useMemo(() => makeRoad(metres, x, z, last), [metres, x, z, last]);
  const rest = useRef<SVGGElement>(null);
  const shown = useRef<SVGGElement>(null);
  const start = useRef<SVGGElement>(null);
  const arrow = useRef<SVGPathElement>(null);
  const places = useRef<SVGGElement>(null);
  const bars = useRef<SVGGElement>(null);
  const signs = useRef<SVGGElement>(null);
  const dot = useRef<SVGCircleElement>(null);
  const svg = useRef<SVGSVGElement>(null);

  const now = useRef<Now | null>(null);
  const movement = useRef<Movement | null>(null);
  const frame = useRef(0);
  const goal = useRef("");
  useCursorWithin(range);

  const isPart = range[0] > 0 || range[1] < last;
  const straight = flat ? 1 : 0;

  /** Everything at one moment. `share` goes from 0 to 1 during a movement. */
  const moment = (from: Now | null, unrolls: boolean, share: number): Now => {
    const mix = (a: number, b: number) => a + (b - a) * share;
    const unrolled = from ? mix(from.flat, straight) : straight;
    const shape = unroll(road!, unrolled);
    let box = boxOf(shape, range);
    if (from && share < 1) box = between(unrolls ? boxOf(shape, from.range) : from.box, box, share);
    const pixels = toPixels(shape, fit(box, width, height, roomFor(unrolled)));
    const selected = from ? mix(from.selected, +isPart) : +isPart;
    // Going back to the whole lap, the old part stays clear until the rest is too.
    const clear = from && !isPart && share < 1 ? from.range : range;
    return { road: road!, flat: unrolled, selected, range: clear, box, pixels, offsets: new Map() };
  };

  /** Where the numbers and the arrow end up. The arrow has number 0. */
  const settle = (at: Now): Map<number, Offset> => {
    const metre = (place: number) => clamp(Math.round(place), 0, at.road.count - 1);
    const spots = zones.map((zone) => metre(zone.slowest_m));
    const line = WIDTHS.loss * thickness(at);
    let offsets: Offset[];
    if (flat) {
      const xs = spots.map((spot) => at.pixels.x[spot]);
      const free = spread(xs, zones.some((zone) => zone.text) ? 44 : 2 * SIGN + 2);
      offsets = xs.map((pixel, i) => [free[i] - pixel, -SIGN - 12]);
    } else {
      offsets = placeNumbers(at.pixels, at.road.heading, spots, { width, height, radius: SIGN, line });
    }
    const taken = spots.map((spot, i): Offset => [at.pixels.x[spot] + offsets[i][0], at.pixels.y[spot] + offsets[i][1]]);
    const [beside] = flat
      ? [[0, 20] as const]
      : placeNumbers(at.pixels, at.road.heading, [0], { width, height, radius: 8, line }, taken);
    return new Map([[0, beside], ...zones.map((zone, i) => [zone.number, offsets[i]] as const)]);
  };

  const draw = (at: Now) => {
    const { pixels, range: clear } = at;
    const big = thickness(at);
    const step = Math.max(1, Math.floor((1.5 * (at.box[1] - at.box[0])) / width));
    const line = (from: number, to: number) => roadPath(at.road, pixels, from, to, step);
    const layer = (group: SVGGElement | null, [a, b]: Range) => {
      if (!group) return;
      const [way, tinted, gained, lost] = group.children;
      set(way, { d: line(a, b), "stroke-width": ROAD * big });
      tints.forEach((tint, i) => {
        const [from, to] = [Math.max(a, tint.from), Math.min(b, tint.to)];
        set(tinted.children[i], { d: from < to ? line(from, to) : "", "stroke-width": ROAD * big });
      });
      for (const [path, kind] of [[gained, "gain"], [lost, "loss"]] as const) {
        const d = parts
          .filter((part) => part.kind === kind && part.from < b && part.to > a)
          .map((part) => line(Math.max(a, part.from), Math.min(b, part.to)))
          .join("");
        set(path, { d, "stroke-width": WIDTHS[kind] * big });
      }
    };
    const faded = 1 - (1 - FADED) * at.selected;
    layer(rest.current, [0, last]);
    set(rest.current, { opacity: faded });
    if (at.selected) layer(shown.current, clear);
    set(shown.current, { display: at.selected ? "inline" : "none" });

    const inside = (metre: number) => metre >= clear[0] && metre <= clear[1];
    const placeOf = (metre: number) => `translate(${pixels.x[metre].toFixed(1)} ${pixels.y[metre].toFixed(1)})`;
    const turn = (at.road.heading[0] * (1 - at.flat) * 180) / Math.PI;
    const beside = at.offsets.get(0) ?? [0, 0];
    const startLook = inside(0) ? 1 : faded;
    set(start.current, { transform: `${placeOf(0)} rotate(${turn.toFixed(1)})`, opacity: startLook });
    set(arrow.current, {
      transform: `translate(${beside[0].toFixed(1)} ${beside[1].toFixed(1)}) ${placeOf(0)} rotate(${turn.toFixed(1)})`,
      opacity: startLook,
    });
    offTrack.forEach((place, i) => {
      const from = clamp(Math.round(place.start_m), 0, last);
      const group = places.current?.children[i];
      const [stretch, halo, cross] = group ? [...group.children].slice(1) : []; // after the title
      set(group, { opacity: inside(from) ? 1 : faded });
      set(stretch, { d: line(from, clamp(Math.round(from + place.length_m), from, last)) });
      set(halo, { transform: placeOf(from) });
      set(cross, { transform: placeOf(from) });
    });

    const most = Math.max(50, ...zones.map((zone) => Math.abs(zone.value ?? 0)));
    zones.forEach((zone, i) => {
      const spot = clamp(Math.round(zone.slowest_m), 0, last);
      const [dx, dy] = at.offsets.get(zone.number) ?? [0, 0];
      const [cx, cy] = [pixels.x[spot] + dx, pixels.y[spot] + dy];
      // Outside the selected part only the ring fades: a number has to stay readable (R1.3).
      const sign = signs.current?.children[i];
      set(sign, { transform: `translate(${cx.toFixed(1)} ${cy.toFixed(1)})` });
      set(sign?.children[0], { "stroke-opacity": inside(spot) ? 1 : faded });
      set(sign?.children[1], { "data-outside": inside(spot) ? 0 : 1 });
      // The bars come in the last third of the unrolling.
      const bar = bars.current?.children[i];
      const visible = clamp(at.flat * 3 - 2, 0, 1) * (inside(spot) ? 1 : 0);
      set(bar, { opacity: visible, display: visible ? "inline" : "none" });
      if (!visible) return;
      const value = zone.value ?? 0;
      const long = (Math.abs(value) / most) * (height / 2 - 50) * (value < 0 ? 0.6 : 1);
      const wide = clamp(((zone.end_m - zone.start_m) * width) / (at.box[1] - at.box[0]) - 6, 4, 40);
      const y = pixels.y[spot] + (value < 0 ? -44 - long : 8);
      set(bar?.children[0], { x: cx - wide / 2, y, width: wide, height: long });
      set(bar?.children[1], { x: cx, y: value < 0 ? y - 5 : y + long + 17 });
    });
    mark(cursor.get());
  };

  const mark = (metre: number) => {
    const at = now.current;
    if (!at || !dot.current) return;
    const place = clamp(metre, 0, last);
    const a = Math.floor(place);
    const b = Math.min(at.road.count - 1, a + 1);
    const { x: xs, y: ys } = at.pixels;
    const unknown = at.road.missing[a] || (place > a && at.road.missing[b]);
    set(dot.current, {
      display: unknown ? "none" : "inline",
      cx: xs[a] + (xs[b] - xs[a]) * (place - a),
      cy: ys[a] + (ys[b] - ys[a]) * (place - a),
    });
    if (svg.current) svg.current.dataset.metre = String(Math.round(place));
  };

  useLayoutEffect(() => {
    if (!width || !road) return;
    const before = now.current;
    const wanted = `${straight} ${range[0]} ${range[1]}`;
    if (!before || !sameRoad(before.road, road) || calm()) movement.current = null;
    else if (goal.current !== wanted)
      movement.current = { from: before, unrolls: before.flat !== straight, start: null };
    goal.current = wanted;

    const end = moment(null, false, 1);
    end.offsets = settle(end);
    const paint = (time?: number) => {
      const moving = movement.current;
      let at = end;
      if (moving) {
        if (time !== undefined) moving.start ??= time;
        const share = time === undefined || moving.start === null ? 0 : clamp((time - moving.start) / TIME, 0, 1);
        const eased = (moving.unrolls ? slowBothEnds : slowEnd)(share);
        if (share < 1) {
          at = moment(moving.from, moving.unrolls, eased);
          for (const [number, to] of end.offsets) {
            const from = moving.from.offsets.get(number) ?? to;
            at.offsets.set(number, [from[0] + (to[0] - from[0]) * eased, from[1] + (to[1] - from[1]) * eased]);
          }
          frame.current = requestAnimationFrame(paint);
        } else movement.current = null;
      }
      now.current = at;
      draw(at);
    };
    // A drawing by React in the middle of a movement goes on from the same time.
    paint(movement.current?.start == null ? undefined : performance.now());
    return () => cancelAnimationFrame(frame.current);
  });
  useLayoutEffect(() => cursor.on(mark));

  const layer = (ref: RefObject<SVGGElement>) => (
    <g ref={ref} fill="none" strokeLinejoin="round" strokeLinecap="round">
      <path data-part="road" stroke="var(--road)" />
      <g>{tints.map((tint, i) => <path key={i} stroke={tint.colour} />)}</g>
      <path data-part="gain" stroke="var(--gain)" />
      <path data-part="loss" stroke="var(--loss)" strokeLinecap="butt" />
    </g>
  );

  if (!road) return <div ref={host} />;
  return (
    <div ref={host} style={{ minWidth: 0 }}>
      {!width ? (
        <div style={{ height }} />
      ) : (
        <svg
          ref={svg}
          data-map={title}
          width={width}
          height={height}
          role="group"
          aria-label={title}
          style={{ display: "block", overflow: "hidden", font: `400 14px ${FONT}`, touchAction: "pan-y" }}
          onPointerMove={(event) => {
            const at = now.current;
            if (!at) return;
            const metre = nearestMetre(at.pixels, at.road, ...placeIn(event.currentTarget, event), range);
            if (metre !== null) cursor.set(metre);
          }}
        >
          {layer(rest)}
          {layer(shown)}
          <g ref={places} fill="none" stroke="var(--ink)" strokeLinecap="round">
            {offTrack.map((place, i) => (
              <g key={i} data-off-track>
                <title>
                  {`A wheel left the track at ${Math.round(place.start_m)} m, for ${Math.max(1, Math.round(place.length_m))} m`}
                </title>
                <path strokeWidth={3} />
                <path d="M-5-5L5 5M5-5L-5 5" stroke="var(--bg)" strokeWidth={6} />
                <path d="M-5-5L5 5M5-5L-5 5" strokeWidth={2.5} />
              </g>
            ))}
          </g>
          <g ref={bars} textAnchor="middle">
            {zones.map((zone) => (
              <g key={zone.number} display="none">
                <rect fill={(zone.value ?? 0) < 0 ? "var(--gain)" : "var(--loss)"} />
                <text style={{ fill: "var(--ink)" }}>{zone.text}</text>
              </g>
            ))}
          </g>
          <g ref={start} data-start>
            <path d="M0-11V11" stroke="var(--ink)" strokeWidth={3} />
          </g>
          <path ref={arrow} d="M-7 0H6M1-5L6 0L1 5" fill="none" stroke="var(--ink)" strokeWidth={2} />
          <g ref={signs} textAnchor="middle" fontWeight={600}>
            {zones.map((zone) => (
              <g
                key={zone.number}
                data-zone={zone.number}
                {...(onZone && {
                  role: "button",
                  tabIndex: 0,
                  "aria-label": zone.name ?? `Open zone ${zone.number}`,
                  style: { cursor: "pointer" },
                  onClick: () => onZone(zone.number),
                  onKeyDown: (event) => {
                    if (event.key !== "Enter" && event.key !== " ") return;
                    event.preventDefault();
                    onZone(zone.number);
                  },
                })}
              >
                <circle r={SIGN} fill="var(--bg)" stroke="var(--ink)" strokeWidth={2} />
                <text y={5} className="map-number">
                  {zone.number}
                </text>
              </g>
            ))}
          </g>
          <circle ref={dot} data-dot r={8} fill="var(--me)" stroke="var(--bg)" strokeWidth={2} pointerEvents="none" />
        </svg>
      )}
    </div>
  );
}

/** Roads are thicker when a part of the circuit fills the map. */
const thickness = (at: Now) => 1 + 0.8 * (1 - at.flat) * at.selected;

/** The road between two metres, with a point every `step` metres and none where it is missing. */
function roadPath(road: Road, pixels: Shape, from: number, to: number, step: number): string {
  let d = "";
  let pen = false;
  const end = Math.min(road.count - 1, Math.floor(to));
  for (let i = Math.max(0, Math.ceil(from)); i <= end; i++) {
    if (road.missing[i]) {
      pen = false;
      continue;
    }
    if (pen && i % step && i !== end && !road.missing[i + 1]) continue;
    d += `${pen ? "L" : "M"}${pixels.x[i].toFixed(1)} ${pixels.y[i].toFixed(1)}`;
    pen = true;
  }
  return d;
}

export interface OutlineProps {
  points: Points;
  /** Pixels per metre. Give all circuits of a list the same: `commonScale`. */
  perMetre: number;
  width: number;
  height: number;
  line?: number;
  colour?: string;
  /** For screen readers. Without it they skip the drawing, because a text is next to it. */
  title?: string;
}

/** A small, still circuit, for Home and the list of drives. It shrinks with its column. */
export function Outline(props: OutlineProps) {
  const { points, perMetre, width, height, line = 5, colour = "var(--road)", title } = props;
  return (
    <svg
      viewBox={`${-width / 2} ${-height / 2} ${width} ${height}`}
      width="100%"
      style={{ display: "block", maxWidth: width }}
      {...(title ? { role: "img", "aria-label": title } : { "aria-hidden": true })}
    >
      <path d={outlinePath(points, perMetre)} fill="none" stroke={colour} strokeWidth={line} strokeLinejoin="round" />
    </svg>
  );
}

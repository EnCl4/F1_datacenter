import { useId, useLayoutEffect, useRef, type KeyboardEvent, type PointerEvent } from "react";
import { FONT, Header, Label, placeIn, Swatch, Ticks, useCursorWithin, useWidth } from "./base";
import { cursor } from "./cursor";
import type { Zone } from "./geometry";
import {
  areaPath, byMetre, clamp, extent, linePath, lowHigh, MARGIN, metreScale, partBetween, scale, spread, valueAt,
  type Range, type Values,
} from "./scale";

export interface ChartLine {
  values: Values;
  /** The metres of this line, when it belongs to another lap than `x`. */
  x?: Values;
  /** A CSS colour, such as "var(--me)". */
  colour: string;
  /** Shown above the chart with the value at the mark. Without it, the line has no text. */
  name?: string;
  width?: number;
  dashed?: boolean;
  /** Fills down to zero in the colour of the line, as for throttle and brake. */
  filled?: boolean;
  /** Draws the values downwards from zero. The text shows them as they are. */
  down?: boolean;
}

export interface ChartProps {
  /** The name of the chart, on the page and for screen readers. */
  title: string;
  /** The most important line first: it is on top. Filled ones are under all others. */
  lines: ChartLine[];
  /** The metre of each value: `distance_m` of the trace. */
  x: Values;
  /** The metres to show. Give every chart and the map of a page the same. */
  range: Range;
  height?: number;
  unit?: string;
  /** Text of the axis. */
  format?: (value: number) => string;
  /** Text of the value at the mark, without the unit. The same as the axis, unless given. */
  formatValue?: (value: number) => string;
  /** The lowest and highest value of the axis. Without them, those of the part shown. */
  min?: number;
  max?: number;
  ticks?: number[];
  /** Higher values are drawn lower. */
  invert?: boolean;
  /** Fills the first line up to zero. Says what a value above zero means; below is the opposite. */
  fill?: "lost" | "gained";
  /** Grey bands at the braking zones, with their numbers above if `zoneNumbers` is on. */
  zones?: readonly Zone[];
  zoneNumbers?: boolean;
  /** A short text at the right, such as "Drag to select a part". */
  hint?: string;
  /** A part of at least 64 m was selected. Without it, nothing can be selected. */
  onSelect?: (from: number, to: number) => void;
  /** Double-click or Esc: go back to the whole lap. */
  onWhole?: () => void;
}

const wholeNumber = (value: number) => String(Math.round(value));

/** Lines by distance. Pointing at it moves the mark of every chart and map (design 5.3). */
export function Chart(props: ChartProps) {
  const { title, lines, x, range, height = 220, unit, format = wholeNumber } = props;
  const { invert, fill, zones = [], hint, onSelect, onWhole } = props;
  const [from, to] = range;
  const [host, width] = useWidth();
  const clip = useId();
  const svg = useRef<SVGSVGElement>(null);
  const mark = useRef<SVGLineElement>(null);
  const chosen = useRef<SVGRectElement>(null);
  const texts = useRef<HTMLDivElement>(null);
  /** Where a selection started, by dragging or with Enter. */
  const start = useRef<{ metre: number; dragging: boolean } | null>(null);
  useCursorWithin(range);

  const top = props.zoneNumbers ? 20 : 0;
  const bottom = top + height;
  const known = lines.map((line) => byMetre(line.x ?? x, line.values));
  const drawn = known.map((line, i) => (lines[i].down ? line.map((v) => -v) : line));
  const found = extent(drawn, range);
  const zero = fill || lines.some((line) => line.filled) ? 0 : null;
  const low = props.min ?? Math.min(found?.[0] ?? 0, zero ?? Infinity);
  const high = props.max ?? Math.max(found?.[1] ?? 1, zero ?? -Infinity);
  const end = high === low ? low + 1 : high; // a value that never changes
  const across = metreScale(range, width);
  const up = invert
    ? scale(low, end, top + 6, bottom - 6)
    : scale(low, end, bottom - 6, top + 6);
  const right = Math.max(MARGIN.left + 1, width - MARGIN.right);
  const segments = width ? drawn.map((line) => lowHigh(line, range, right - MARGIN.left)) : [];
  const named = lines.map((line, i) => ({ ...line, i })).filter((line) => line.name || lines.length === 1);
  const write = (i: number, metre: number) => {
    const value = valueAt(known[i], metre);
    if (value === null) return "–";
    return (props.formatValue ?? format)(value) + (unit ? ` ${unit}` : "");
  };
  const say = (metre: number) =>
    `${start.current ? `Selecting from ${start.current.metre} m. ` : ""}${Math.round(metre)} m: ` +
    named.map((line) => `${line.name ? `${line.name} ` : ""}${write(line.i, metre)}`).join(", ");

  const moveTo = (place: number) => {
    const metre = clamp(place, from, to);
    const pixel = String(across.toPixel(metre));
    mark.current?.setAttribute("x1", pixel);
    mark.current?.setAttribute("x2", pixel);
    const values = texts.current?.querySelectorAll("[data-value]") ?? [];
    named.forEach((line, n) => {
      const text = write(line.i, metre);
      if (values[n] && values[n].textContent !== text) values[n].textContent = text;
    });
    const box = svg.current;
    if (!box) return;
    box.dataset.metre = String(Math.round(metre));
    // Screen readers only follow the chart that has the focus.
    if (document.activeElement === box) {
      box.setAttribute("aria-valuenow", String(Math.round(metre)));
      box.setAttribute("aria-valuetext", say(metre));
    }
    showChosen(metre);
  };
  const showChosen = (metre: number) => {
    const a = across.toPixel(start.current?.metre ?? metre);
    const b = across.toPixel(metre);
    chosen.current?.setAttribute("x", String(Math.min(a, b)));
    chosen.current?.setAttribute("width", String(start.current ? Math.abs(b - a) : 0));
  };
  useLayoutEffect(() => cursor.on(moveTo));

  const begin = (metre: number, dragging: boolean) => {
    start.current = { metre, dragging };
    moveTo(metre);
  };
  const stop = (select: boolean) => {
    const part = start.current && partBetween(start.current.metre, cursor.get());
    start.current = null;
    moveTo(cursor.get());
    if (select && part) onSelect?.(part[0], part[1]);
  };
  const metreAt = (event: PointerEvent<SVGSVGElement>) =>
    clamp(Math.round(across.toValue(placeIn(event.currentTarget, event)[0])), from, to);

  const onKeyDown = (event: KeyboardEvent) => {
    const step = { ArrowLeft: -10, ArrowRight: 10 }[event.key];
    if (step) cursor.set(clamp(Math.round(cursor.get()) + step * (event.shiftKey ? 10 : 1), from, to));
    else if (event.key === "Enter" && onSelect) {
      if (start.current) stop(true);
      else begin(Math.round(cursor.get()), false);
    } else if (event.key === "Escape") {
      if (start.current) stop(false);
      else onWhole?.();
    } else return;
    event.preventDefault();
  };

  const bands = zones
    .map((zone) => ({
      number: zone.number,
      a: clamp(zone.slowest_m - 96, from, to),
      b: clamp(zone.slowest_m + 80, from, to),
    }))
    .filter((band) => band.b > band.a)
    .map((band) => ({ number: band.number, a: across.toPixel(band.a), b: across.toPixel(band.b) }));
  const numbers = spread(bands.map((band) => (band.a + band.b) / 2), 18);
  const line0 = up.toPixel(0);

  return (
    <div ref={host} style={{ minWidth: 0 }}>
      <div ref={texts}>
        <Header title={title} hint={hint}>
          {named.map((line) => (
            <span key={line.i} style={{ display: "flex", alignItems: "center", gap: 6 }}>
              {line.name && <Swatch colour={line.colour} dashed={line.dashed} name={line.name} />}
              <span data-value style={{ fontFamily: FONT, whiteSpace: "nowrap" }} />
            </span>
          ))}
        </Header>
      </div>
      {!width ? (
        <div style={{ height: bottom }} />
      ) : (
        <svg
          ref={svg}
          data-chart={title}
          width={width}
          height={bottom}
          role="slider"
          tabIndex={0}
          aria-label={title}
          aria-valuemin={from}
          aria-valuemax={to}
          aria-valuenow={Math.round(clamp(cursor.get(), from, to))}
          style={{ display: "block", overflow: "visible", cursor: "crosshair", touchAction: "pan-y", userSelect: "none" }}
          onKeyDown={onKeyDown}
          onFocus={() => moveTo(cursor.get())}
          onBlur={() => start.current && !start.current.dragging && stop(false)}
          onPointerDown={(event) => {
            if (event.button !== 0) return;
            const metre = metreAt(event);
            cursor.set(metre);
            if (!onSelect) return;
            event.currentTarget.setPointerCapture(event.pointerId);
            begin(metre, true);
          }}
          onPointerMove={(event) => cursor.set(metreAt(event))}
          onPointerUp={() => start.current?.dragging && stop(true)}
          onPointerCancel={() => start.current?.dragging && stop(false)}
          onDoubleClick={() => onWhole?.()}
        >
          {bands.map((band, i) => (
            <g key={band.number}>
              <rect x={band.a} y={top} width={band.b - band.a} height={height} fill="var(--line)" opacity={0.35} />
              {props.zoneNumbers && (
                <Label x={numbers[i]} y={14} anchor="middle" size={14}>
                  {band.number}
                </Label>
              )}
            </g>
          ))}
          <Ticks
            ticks={props.ticks ?? [low, (low + high) / 2, high]}
            y={up}
            left={MARGIN.left}
            right={right}
            format={format}
          />
          {!found && (
            <Label x={(MARGIN.left + right) / 2} y={(top + bottom) / 2 + 5} anchor="middle" size={14}>
              No data in this part of the lap.
            </Label>
          )}
          <clipPath id={`${clip}all`}>
            <rect x={MARGIN.left} y={top} width={right - MARGIN.left} height={height} />
          </clipPath>
          <g clipPath={`url(#${clip}all)`} fill="none" strokeLinejoin="round" strokeLinecap="round">
            {fill && segments[0] && (
              <Difference
                id={clip}
                d={areaPath(segments[0], across, up, 0)}
                line={line0}
                top={top}
                bottom={bottom}
                right={right}
                above={(fill === "lost") !== !!invert ? "loss" : "gain"}
              />
            )}
            {lines.map(
              (line, i) =>
                line.filled && (
                  <path key={i} d={areaPath(segments[i], across, up, 0)} fill={line.colour} opacity={0.55} />
                ),
            )}
            {lines
              .map(
                (line, i) =>
                  !line.filled && (
                    <path
                      key={i}
                      data-line={line.name}
                      d={linePath(segments[i], across, up)}
                      stroke={line.colour}
                      strokeWidth={line.width ?? (line.dashed ? 2 : 2.5)}
                      strokeDasharray={line.dashed ? "6 5" : undefined}
                      strokeLinecap={line.dashed ? "butt" : undefined}
                    />
                  ),
              )
              .reverse()}
          </g>
          {fill && <line x1={MARGIN.left} x2={right} y1={line0} y2={line0} stroke="var(--ink)" strokeWidth={1.5} />}
          <rect ref={chosen} y={top} height={height} width={0} fill="var(--ink)" opacity={0.15} />
          <line ref={mark} y1={top} y2={bottom} stroke="var(--ink)" strokeWidth={1.5} />
        </svg>
      )}
    </div>
  );
}

/** One area in two colours: `above` over the zero line, and the opposite under it. */
function Difference(props: {
  id: string;
  d: string;
  line: number;
  top: number;
  bottom: number;
  right: number;
  above: "loss" | "gain";
}) {
  const { id, d, top, bottom, right, above } = props;
  const line = clamp(props.line, top, bottom);
  return (
    <>
      {[
        { colour: above, y: top, height: line - top },
        { colour: above === "loss" ? "gain" : "loss", y: line, height: bottom - line },
      ].map((side) => (
        <g key={side.colour}>
          <clipPath id={id + side.colour}>
            <rect x={MARGIN.left} y={side.y} width={right - MARGIN.left} height={side.height} />
          </clipPath>
          <path d={d} fill={`var(--${side.colour})`} opacity={0.3} clipPath={`url(#${id}${side.colour})`} />
        </g>
      ))}
    </>
  );
}

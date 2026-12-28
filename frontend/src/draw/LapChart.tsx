import { useState, type KeyboardEvent, type MouseEvent } from "react";
import { FONT, Header, Label, placeIn, Ticks, useWidth } from "./base";
import { clamp, LAP_MARGIN, lapScale, scale, spread, type LapScale, type Scale, type Values } from "./scale";

export interface LapLine {
  /** One value for each entry of `laps`. */
  values: Values;
  /** A CSS colour. */
  colour: string;
  /** Given to `onLine` when the line is clicked. */
  id?: string | number;
  name?: string;
  /** Writes the name at the right end of the line. */
  named?: boolean;
  /** One of the highlighted lines: bold name, and a dot at the chosen lap. */
  strong?: boolean;
  width?: number;
  dashed?: boolean;
  /** Ends with a cross, for a car that stopped. */
  stopped?: boolean;
}

export interface LapChartProps {
  title: string;
  /** Only for screen readers, when the page has its own heading. */
  hideTitle?: boolean;
  /** Text next to the title, such as "Front left: 90 °C". */
  value?: string;
  /** Lap numbers, going up. All charts below each other need the same. */
  laps: readonly number[];
  /** Lines in drawing order: the last one is on top. */
  lines: readonly LapLine[];
  /** `points` are dots with a thin line; `bars` start at zero. */
  kind?: "lines" | "points" | "bars";
  height?: number;
  format?: (value: number) => string;
  /** Lowest and highest value of the axis. Lines outside have a gap; points stay at the edge. */
  min?: number;
  max?: number;
  ticks?: readonly number[];
  invert?: boolean;
  /** The chosen lap, marked with a band, or with a thin line. */
  lap?: number | null;
  mark?: "band" | "line";
  /** Choosing a lap with a click, or with left, right and Enter. */
  onLap?: (lap: number) => void;
  /** Pointing or pressing left and right is enough to choose a lap. */
  follow?: boolean;
  /** Clicking a line, up to 16 px away. */
  onLine?: (id: string | number) => void;
  /** Writes the lap numbers under the chart. */
  lapNumbers?: boolean;
  /** Keeps the room of the names at the right, to match a chart that has them. */
  nameRoom?: boolean;
  /** For `points`: laps drawn hollow, such as those that don't count, and the best lap. */
  hollow?: readonly boolean[];
  best?: number | null;
  /** A thick line across, such as "you" in a chart of gaps. */
  level?: { value: number; colour: string };
  /** Quiet texts inside, at the top and bottom left. */
  above?: string;
  below?: string;
}

/** Values by lap number, for Car, Race and After the drive. */
export function LapChart(props: LapChartProps) {
  const { title, laps, lines, kind = "lines", height = 200, invert } = props;
  const { lap, mark = "band", onLap, onLine, follow } = props;
  const format = props.format ?? ((value: number) => String(Math.round(value)));
  const [host, width] = useWidth();
  /** The lap the arrow keys are at, until Enter chooses it. */
  const [aimed, setAimed] = useState<number | null>(null);
  if (!laps.length) return <div ref={host} />;

  const names = props.nameRoom || lines.some((line) => line.named);
  const x = lapScale(laps[0], laps[laps.length - 1], width, names);
  const right = x.toPixel(laps[laps.length - 1]) + x.step / 2;
  const values = lines.flatMap((line) => line.values.filter((v): v is number => v != null));
  const least = Math.min(...values, ...(kind === "bars" ? [0] : []));
  const most = Math.max(...values, ...(kind === "bars" ? [0] : []));
  const spare = (most - least || 1) * 0.08;
  const low = props.min ?? (kind === "bars" ? least : least - spare);
  const high = props.max ?? most + spare;
  const roof = props.best != null ? 32 : 8;
  const y = invert ? scale(low, high, roof, height - 8) : scale(low, high, height - 6, roof);
  const [first, last] = [props.min ?? least, props.max ?? most];
  const ticks = props.ticks ?? [first, (first + last) / 2, last];
  const inside = (value: number) => value >= low && value <= high;
  const chosen = aimed ?? lap ?? null;
  const at = chosen === null ? -1 : laps.indexOf(chosen);

  const nearest = (event: MouseEvent) => {
    const wanted = x.toLap(placeIn(event.currentTarget, event)[0]);
    return laps.reduce((a, b) => (Math.abs(b - wanted) < Math.abs(a - wanted) ? b : a));
  };
  const lineAt = (event: MouseEvent, index: number) => {
    const height = placeIn(event.currentTarget, event)[1];
    let found: string | number | null = null;
    let reach = 16;
    for (const line of lines) {
      const value = line.values[index];
      if (value == null || line.id === undefined || !inside(value)) continue;
      const distance = Math.abs(y.toPixel(value) - height);
      if (distance <= reach) [reach, found] = [distance, line.id];
    }
    return found;
  };
  const onClick = (event: MouseEvent) => {
    setAimed(null);
    const wanted = nearest(event);
    const line = onLine ? lineAt(event, laps.indexOf(wanted)) : null;
    if (line !== null) onLine!(line);
    if (line === null || follow) onLap?.(wanted);
  };
  const onKeyDown = (event: KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (step) {
      const next = laps[clamp((at < 0 ? 0 : at) + step, 0, laps.length - 1)];
      if (follow) onLap?.(next);
      else setAimed(next);
    } else if (event.key === "Enter" && aimed !== null) {
      setAimed(null);
      onLap?.(aimed);
    } else if (event.key === "Escape" && aimed !== null) setAimed(null);
    else return;
    event.preventDefault();
  };

  const say = (index: number) => {
    const told = lines.filter((line) => lines.length < 6 || line.strong);
    return (
      `Lap ${laps[index]}: ` +
      told
        .map((line) => {
          const value = line.values[index];
          return (line.name && lines.length > 1 ? `${line.name} ` : "") + (value == null ? "no data" : format(value));
        })
        .join(", ")
    );
  };

  const clickable = !!(onLap || onLine);
  const every = [1, 2, 5, 10, 20].find((n) => x.step * n >= 22) ?? 50;
  /** The first and the chosen lap win against a number that would touch them. */
  const numbered = (n: number) => {
    if (n === lap) return true;
    if (n % every && n !== laps[0]) return false;
    return ![laps[0], lap].some((other) => other != null && other !== n && Math.abs(other - n) * x.step < 20);
  };
  return (
    <div ref={host} style={{ minWidth: 0 }}>
      {!props.hideTitle && (
        <Header title={title}>{props.value && <span style={{ fontFamily: FONT }}>{props.value}</span>}</Header>
      )}
      {!width ? (
        <div style={{ height }} />
      ) : (
        <svg
          data-chart={title}
          data-lap={lap ?? undefined}
          width={width}
          height={height + (props.lapNumbers ? 22 : 0)}
          aria-label={title}
          style={{ display: "block", overflow: "visible", cursor: clickable ? "pointer" : undefined, userSelect: "none" }}
          onClick={clickable ? onClick : undefined}
          {...(follow && {
            onPointerMove: (event: MouseEvent) => {
              const wanted = nearest(event);
              if (wanted !== lap) onLap?.(wanted);
            },
          })}
          {...(onLap
            ? {
                role: "slider",
                tabIndex: 0,
                "aria-valuemin": laps[0],
                "aria-valuemax": laps[laps.length - 1],
                "aria-valuenow": chosen ?? laps[0],
                "aria-valuetext": at < 0 ? "No lap chosen" : say(at),
                onKeyDown,
                onBlur: () => setAimed(null),
              }
            : { role: "img" })}
        >
          {at >= 0 && (mark === "band" || aimed !== null) && (
            <rect
              x={x.toPixel(laps[at]) - x.step / 2}
              width={x.step}
              height={height}
              fill="var(--ink)"
              fillOpacity={aimed === null ? 0.1 : 0.05}
              stroke={aimed === null ? "none" : "var(--ink)"}
              strokeDasharray="4 3"
            />
          )}
          <Ticks ticks={[...ticks]} y={y} left={LAP_MARGIN.left} right={right} format={format} />
          {props.level && (
            <line
              x1={LAP_MARGIN.left}
              x2={right}
              y1={y.toPixel(props.level.value)}
              y2={y.toPixel(props.level.value)}
              stroke={props.level.colour}
              strokeWidth={3}
            />
          )}
          {lines.map((line, i) =>
            kind === "bars" ? (
              <Bars key={i} line={line} laps={laps} x={x} y={y} chosen={lap} />
            ) : (
              <path
                key={i}
                data-line={line.id}
                d={lapPath(
                  kind === "points" ? line.values.map((v) => (v == null ? v : clamp(v, low, high))) : line.values,
                  laps,
                  x,
                  y,
                  kind === "points" ? null : inside,
                )}
                fill="none"
                stroke={line.colour}
                strokeWidth={line.width ?? 2}
                strokeDasharray={line.dashed ? "5 4" : undefined}
                strokeLinejoin="round"
                strokeLinecap={line.dashed ? "butt" : "round"}
              />
            ),
          )}
          {kind === "points" &&
            lines.map((line, i) => <Points key={i} {...props} line={line} x={x} y={y} low={low} high={high} />)}
          {lines.map(
            (line, i) => line.stopped && <Cross key={i} line={line} laps={laps} x={x} y={y} inside={inside} />,
          )}
          <Names lines={lines} laps={laps} left={right + 8} y={y} height={height} inside={inside} />
          {props.above && (
            <Label x={LAP_MARGIN.left + 6} y={18} size={13}>
              {props.above}
            </Label>
          )}
          {props.below && (
            <Label x={LAP_MARGIN.left + 6} y={height - 8} size={13}>
              {props.below}
            </Label>
          )}
          {at >= 0 && mark === "line" && (
            <g>
              <line x1={x.toPixel(laps[at])} x2={x.toPixel(laps[at])} y2={height} stroke="var(--ink)" />
              {lines.map((line, i) => {
                const value = line.strong ? line.values[at] : null;
                if (value == null || !inside(value)) return null;
                const place = { cx: x.toPixel(laps[at]), cy: y.toPixel(value) };
                return <circle key={i} {...place} r={6} fill={line.colour} stroke="var(--bg)" strokeWidth={2} />;
              })}
            </g>
          )}
          {props.lapNumbers &&
            laps.filter(numbered).map((n) => (
              <Label key={n} x={x.toPixel(n)} y={height + 17} anchor="middle" bold={n === lap}>
                {n}
              </Label>
            ))}
          {/* What is under the pointer, as the small text the browser shows */}
          {!follow &&
            laps.map((n, i) => (
              <rect key={n} x={x.toPixel(n) - x.step / 2} width={x.step} height={height} fill="transparent">
                <title>{say(i)}</title>
              </rect>
            ))}
        </svg>
      )}
    </div>
  );
}

/** A line with a gap at a missing lap or value. */
function lapPath(
  values: Values,
  laps: readonly number[],
  x: LapScale,
  y: Scale,
  inside: ((value: number) => boolean) | null,
): string {
  let d = "";
  let last: number | null = null;
  laps.forEach((lap, i) => {
    const value = values[i];
    if (value == null || (inside && !inside(value))) return;
    const place = `${x.toPixel(lap).toFixed(1)} ${y.toPixel(value).toFixed(1)}`;
    // A single lap between two gaps becomes a dot.
    d += last === lap - 1 ? `L${place}` : `M${place}h0`;
    last = lap;
  });
  return d;
}

type Parts = { line: LapLine; laps: readonly number[]; x: LapScale; y: Scale };

function Bars({ line, laps, x, y, chosen }: Parts & { chosen?: number | null }) {
  const zero = y.toPixel(0);
  return (
    <>
      {laps.map((lap, i) => {
        const value = line.values[i];
        if (value == null) return null;
        const top = y.toPixel(value);
        const wide = Math.max(3, x.step * 0.72);
        return (
          <rect
            key={lap}
            x={x.toPixel(lap) - wide / 2}
            y={Math.min(top, zero)}
            width={wide}
            height={Math.max(1, Math.abs(zero - top))}
            fill={lap === chosen ? "var(--me)" : line.colour}
          />
        );
      })}
    </>
  );
}

function Points(props: LapChartProps & { line: LapLine; x: LapScale; y: Scale; low: number; high: number }) {
  const { line, laps, x, y, low, high, lap, hollow, best } = props;
  return (
    <>
      {laps.map((n, i) => {
        const value = line.values[i];
        if (value == null) return null;
        const [cx, cy] = [x.toPixel(n), y.toPixel(clamp(value, low, high))];
        const colour = n === lap ? "var(--me)" : "var(--ink)";
        const radius = n === lap ? 7 : clamp(x.step * 0.35, 2, 5);
        return (
          <g key={n}>
            <circle
              cx={cx}
              cy={cy}
              r={radius}
              fill={hollow?.[i] ? "var(--bg)" : colour}
              stroke={colour}
              strokeWidth={hollow ? 2 : 0}
            />
            {n === best && (
              <>
                <circle cx={cx} cy={cy} r={radius + 4} fill="none" stroke="var(--ink)" strokeWidth={2} />
                <text x={cx} y={cy - 16} textAnchor="middle" style={{ font: `400 14px ${FONT}`, fill: "var(--ink)" }}>
                  Best
                </text>
              </>
            )}
          </g>
        );
      })}
    </>
  );
}

/** Index of the last lap of a line that is drawn, or -1. */
const lastDrawn = (line: LapLine, laps: readonly number[], inside: (value: number) => boolean) => {
  for (let i = laps.length - 1; i >= 0; i--) if (line.values[i] != null && inside(line.values[i]!)) return i;
  return -1;
};

function Cross({ line, laps, x, y, inside }: Parts & { inside: (value: number) => boolean }) {
  const i = lastDrawn(line, laps, inside);
  if (i < 0) return null;
  const place = `${x.toPixel(laps[i])} ${y.toPixel(line.values[i]!)}`;
  const colour = line.strong ? line.colour : "var(--mut)";
  return <path d={`M${place}m-4-4l8 8m0-8l-8 8`} fill="none" stroke={colour} strokeWidth={2} />;
}

/** The names at the right, moved apart so they never cover each other. */
function Names(props: {
  lines: readonly LapLine[];
  laps: readonly number[];
  left: number;
  y: Scale;
  height: number;
  inside: (value: number) => boolean;
}) {
  const { lines, laps, left, y, height, inside } = props;
  const named = lines.flatMap((line) => {
    const i = line.named && line.name ? lastDrawn(line, laps, inside) : -1;
    return i < 0 ? [] : [{ line, y: y.toPixel(line.values[i]!) }];
  });
  const places = spread(named.map((n) => n.y), 17, 8, height - 4);
  return (
    <>
      {named.map(({ line }, i) => (
        <text
          key={i}
          x={left}
          y={places[i] + 5}
          style={{ font: `${line.strong ? 700 : 400} 14px ${FONT}`, fill: line.strong ? "var(--ink)" : "var(--mut)" }}
        >
          {line.name!.length > 13 ? `${line.name!.slice(0, 12)}…` : line.name}
        </text>
      ))}
    </>
  );
}

export interface LapRun {
  from: number;
  to: number;
  /** The same text from long to short: the first one that fits is shown. */
  texts: readonly string[];
  /** For screen readers and the pointer. Default: the first text. */
  title?: string;
}

/** Rows of blocks over the same laps, such as tyres and weather under the race chart. */
export function LapRuns(props: {
  title: string;
  laps: readonly number[];
  rows: readonly { name: string; runs: readonly LapRun[]; colour?: string }[];
  lap?: number | null;
  nameRoom?: boolean;
}) {
  const { title, laps, rows, lap, nameRoom = false } = props;
  const [host, width] = useWidth();
  if (!laps.length) return <div ref={host} />;
  const x = lapScale(laps[0], laps[laps.length - 1], width, nameRoom);
  const height = rows.length * 26;
  const tell = (run: LapRun) => `laps ${run.from} to ${run.to}, ${run.title ?? run.texts[0]}`;
  const spoken = rows.map((row) => `${row.name}: ${row.runs.map(tell).join("; ")}`);
  return (
    <div ref={host} style={{ minWidth: 0 }}>
      {!width ? (
        <div style={{ height }} />
      ) : (
        <svg width={width} height={height} role="img" aria-label={`${title}. ${spoken.join(". ")}`} style={{ display: "block" }}>
          {rows.map((row, r) => (
            <g key={row.name}>
              <Label x={LAP_MARGIN.left - 10} y={r * 26 + 17} anchor="end" size={13}>
                {row.name}
              </Label>
              {row.runs.map((run) => {
                const start = x.toPixel(run.from) - x.step / 2;
                const wide = Math.max(2, (run.to - run.from + 1) * x.step - 2);
                const text = run.texts.find((t) => t.length * 7 + 12 < wide);
                return (
                  <g key={run.from}>
                    <title>{run.title ?? run.texts[0]}</title>
                    <rect x={start} y={r * 26 + 2} width={wide} height={20} fill={row.colour ?? "var(--line)"} />
                    <text x={start + 6} y={r * 26 + 17} style={{ font: `400 13px ${FONT}`, fill: "var(--ink)" }}>
                      {text}
                    </text>
                  </g>
                );
              })}
            </g>
          ))}
          {lap != null && <line x1={x.toPixel(lap)} x2={x.toPixel(lap)} y2={height} stroke="var(--ink)" />}
        </svg>
      )}
    </div>
  );
}

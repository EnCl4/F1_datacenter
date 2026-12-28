import type { ReactElement } from "react";
import type { Drive } from "../../calls";
import { useWidth } from "../../draw/base";
import { bestLapLines } from "../../drives";
import * as format from "../../format";

const HEIGHT = 226;
const TOP = 16;
const PLOT = 170;
const LEFT = 64;
const EDGE = 24;
const DATE = 52;

/* One shape for each kind of drive, so that the kind doesn't depend on colour. */
const SHAPES: Record<string, [string, (x: number, y: number) => ReactElement]> = {
  race: ["race", (x, y) => <circle cx={x} cy={y} r={7} />],
  time_trial: ["time trial", (x, y) => <rect x={x - 6.5} y={y - 6.5} width={13} height={13} />],
  qualifying: ["qualifying", (x, y) => <path d={`M${x} ${y - 9}l9 16h-18z`} />],
  practice: ["practice", (x, y) => <path d={`M${x} ${y - 9}l9 9-9 9-9-9z`} />],
  unknown: ["other", (x, y) => <path d={`M${x - 7} ${y - 3}h14v6h-14z`} />],
};

/** The best lap of each drive at a circuit, oldest at the left and fastest at the top. */
export function Progress({
  drives,
  trackId,
  onOpen,
}: {
  drives: readonly Drive[];
  trackId: number;
  onOpen: (uid: string) => void;
}) {
  const [host, width] = useWidth();
  const lines = bestLapLines(drives, trackId);
  // The list is newest first; the chart goes from old to new.
  const all = drives
    .filter((d) => d.track_id === trackId && d.best_lap_ms !== null)
    .reverse();
  // The box is there even without a chart: `useWidth` measures it from the start.
  if (!all.length)
    return (
      <div ref={host}>
        <p className="m">No lap counts here yet, so there is nothing to draw.</p>
      </div>
    );

  const times = all.map((d) => d.best_lap_ms!);
  const low = Math.min(...times);
  const high = Math.max(...times, low + 1000);
  const span = Math.max(width - LEFT - 2 * EDGE, 1);
  const x = (i: number) => LEFT + EDGE + (all.length < 2 ? span / 2 : (i / (all.length - 1)) * span);
  const y = (ms: number) => TOP + ((ms - low) / (high - low)) * PLOT;
  const at = new Map(all.map((d, i) => [d.session_uid, i]));
  // Only as many dates as fit beside each other.
  const step = Math.max(1, Math.ceil((DATE * (all.length - 1)) / span));
  const fastest = times.indexOf(low);
  const kinds = [...new Set(all.map((d) => d.session_category))];

  return (
    <>
      <div ref={host}>
        {width ? (
          <svg width={width} height={HEIGHT} role="group" aria-label="Best lap of each drive">
            {[low, (low + high) / 2, high].map((ms) => (
              <g key={ms}>
                <line x1={LEFT} x2={width} y1={y(ms)} y2={y(ms)} stroke="var(--line)" />
                <text x={LEFT - 8} y={y(ms) + 4} textAnchor="end" className="tick">
                  {format.lapTime(ms)}
                </text>
              </g>
            ))}
            {lines.map((line) =>
              line.drives.length > 1 ? (
                <path
                  key={line.key}
                  d={`M${line.drives
                    .map((d) => `${x(at.get(d.session_uid)!)} ${y(d.best_lap_ms!)}`)
                    .join("L")}`}
                  fill="none"
                  stroke="var(--ink)"
                  strokeWidth={2}
                />
              ) : null,
            )}
            {all.map((d, i) => {
              const text = `${format.dayShort(d.started_at)}, ${format.sessionType(
                d.session_type_name,
              )}, ${d.car_type_name}, ${format.lapTime(d.best_lap_ms)}, ${d.assists_summary}`;
              const [, shape] = SHAPES[d.session_category] ?? SHAPES.unknown;
              return (
                // The buttons below open the same drives from the keyboard.
                <g
                  key={d.session_uid}
                  className="point"
                  fill={i === fastest ? "var(--me)" : "var(--ink)"}
                  stroke="var(--pan)"
                  strokeWidth={2}
                  onClick={() => onOpen(d.session_uid)}
                >
                  <title>{text}</title>
                  {shape(x(i), y(d.best_lap_ms!))}
                </g>
              );
            })}
            <text x={x(fastest)} y={y(low) - 12} textAnchor="middle" className="tick best">
              best
            </text>
            {all.map((d, i) =>
              (all.length - 1 - i) % step === 0 ? (
                <text key={d.session_uid} x={x(i)} y={HEIGHT - 8} textAnchor="middle" className="tick">
                  {format.dayShort(d.started_at)}
                </text>
              ) : null,
            )}
          </svg>
        ) : null}
      </div>
      <div className="row m s legend" aria-hidden="true">
        {kinds.map((kind) => {
          const [name, shape] = SHAPES[kind] ?? SHAPES.unknown;
          return (
            <span key={kind}>
              <svg width={18} height={18} fill="currentColor">
                {shape(9, 9)}
              </svg>{" "}
              {name}
            </span>
          );
        })}
      </div>
    </>
  );
}

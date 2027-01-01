/**
 * A car from above, a single-seater or one with covered wheels: a plain shape with no brand
 * and no colours of a team. It knows nothing about a game. What stands at the tyres or beside the car, and which parts
 * are marked, comes in as data.
 */
import type { KeyboardEvent, ReactNode } from "react";
import { FONT, useWidth } from "../draw/base";

export type Corner = "fl" | "fr" | "rl" | "rr";

export interface DrawnTyre {
  name: string;
  value: string;
  /** A small line under the value. */
  note: string;
  colour: string;
  /** All of it, for screen readers. */
  spoken: string;
}

export type CarPart =
  | "frontLeftWing"
  | "frontRightWing"
  | "rearWing"
  | "floor"
  | "diffuser"
  | "sidepod"
  | "gearbox"
  | "engine";

/** Places beside the car, from front to back. */
const PLACES = {
  frontWing: { y: 38, edge: 66 },
  frontAxle: { y: 118, edge: 96 },
  middle: { y: 204, edge: 54 },
  rearAxle: { y: 318, edge: 96 },
  rearWing: { y: 394, edge: 52 },
} as const;

export interface Callout {
  at: keyof typeof PLACES;
  side: "left" | "right";
  name: string;
  value: string;
  note?: string;
  /** Draws the value in the colour of "you". The note must say why. */
  marked?: boolean;
}

export interface CarDrawingProps {
  /** For screen readers. */
  title: string;
  /** A car with covered wheels. It has no parts to outline and no callouts. */
  covered?: boolean;
  /** Without them, the tyres are plain and there is no text at them. */
  tyres?: Record<Corner, DrawnTyre>;
  chosen?: Corner;
  onChoose?: (corner: Corner) => void;
  callouts?: readonly Callout[];
  /** Parts to outline. Say in words beside the drawing which they are. */
  damaged?: readonly CarPart[];
}

const HEIGHT = 420;
/** Where each wheel stands, from the middle of the car. */
const WHEELS: Record<Corner, { x: number; y: number; wide: number }> = {
  fl: { x: -78, y: 70, wide: 32 },
  fr: { x: 78, y: 70, wide: 32 },
  rl: { x: -74, y: 300, wide: 38 },
  rr: { x: 74, y: 300, wide: 38 },
};

/** At the same height, so that the text beside them stays where it is. */
const COVERED_WHEELS: typeof WHEELS = {
  fl: { x: -66, y: 70, wide: 30 },
  fr: { x: 66, y: 70, wide: 30 },
  rl: { x: -66, y: 300, wide: 32 },
  rr: { x: 66, y: 300, wide: 32 },
};

const BODY = { fill: "var(--line)", stroke: "var(--mut)", strokeWidth: 1.5, strokeLinejoin: "round" } as const;
const FRONT_WING = "M0 20C-26 18-52 22-66 32L-66 50L-58 50L-56 42C-40 34-20 34 0 36Z";

export function CarDrawing(props: CarDrawingProps) {
  const { title, covered = false, tyres, chosen, onChoose, callouts = [], damaged = [] } = props;
  const [host, width] = useWidth();
  const middle = width / 2;
  const mark = (part: CarPart, shape: ReactNode) =>
    damaged.includes(part) ? (
      // An outline, not a colour: the tyres next to it use colours for their values.
      <g data-part={part} fill="none" stroke="var(--ink)" strokeWidth={2} strokeDasharray="3 2">
        {shape}
      </g>
    ) : null;

  return (
    <div ref={host} style={{ minWidth: 0 }}>
      {!width ? (
        <div style={{ height: HEIGHT }} />
      ) : (
        <svg width={width} height={HEIGHT} role="group" aria-label={title} style={{ display: "block" }}>
          <g transform={`translate(${middle} 6)`}>
            {covered ? <Covered /> : <SingleSeater mark={mark} />}
            {(Object.keys(WHEELS) as Corner[]).map((corner) => {
              const { x, y, wide } = (covered ? COVERED_WHEELS : WHEELS)[corner];
              const on = chosen === corner;
              return (
                <rect
                  key={corner}
                  data-tyre={corner}
                  x={x - wide / 2}
                  y={y}
                  width={wide}
                  height={66}
                  rx={7}
                  style={{ fill: tyres?.[corner].colour ?? "var(--road)" }}
                  stroke={on ? "var(--me)" : "var(--bg)"}
                  strokeWidth={on ? 4 : 2}
                />
              );
            })}
          </g>
          {tyres &&
            (Object.keys(WHEELS) as Corner[]).map((corner) => (
              <TyreText
                key={corner}
                corner={corner}
                tyre={tyres[corner]}
                middle={middle}
                on={chosen === corner}
                onChoose={onChoose}
              />
            ))}
          {callouts.map((callout) => (
            <Beside key={`${callout.side} ${callout.at}`} callout={callout} middle={middle} />
          ))}
        </svg>
      )}
    </div>
  );
}

function SingleSeater({ mark }: { mark: (part: CarPart, shape: ReactNode) => ReactNode }) {
  return (
    <>
      <path
        d="M-70 84L-14 98M-70 118L-17 124M70 84L14 98M70 118L17 124M-62 318L-16 310M-62 346L-14 344M62 318L16 310M62 346L14 344"
        stroke="var(--mut)"
        strokeWidth={3}
      />
      <path d={FRONT_WING} {...BODY} />
      <path d={FRONT_WING} {...BODY} transform="scale(-1 1)" />
      {mark("frontLeftWing", <path d={FRONT_WING} />)}
      {mark("frontRightWing", <path d={FRONT_WING} transform="scale(-1 1)" />)}
      <path
        d="M-7 24C-12 60-17 96-20 136L-26 158C-44 164-54 178-54 200L-50 262C-44 296-24 318-17 366L17 366C24 318 44 296 50 262L54 200C54 178 44 164 26 158L20 136C17 96 12 60 7 24Q0 18-7 24Z"
        {...BODY}
      />
      {mark("floor", <path d="M-54 262L-50 262C-44 296-24 318-17 366L-34 362ZM54 262L50 262C44 296 24 318 17 366L34 362Z" />)}
      {mark("sidepod", <path d="M-50 182L-30 176L-28 258L-47 254ZM50 182L30 176L28 258L47 254Z" />)}
      <path d="M-15 176C-15 154 15 154 15 176L13 212L-13 212Z" fill="var(--bg)" stroke="var(--mut)" strokeWidth={1.5} />
      <circle cy={192} r={9} fill="var(--me)" />
      <path d="M0 158V174M-17 206C-19 166 19 166 17 206" fill="none" stroke="var(--ink)" strokeWidth={3} />
      <path d="M-9 222L0 214L9 222L4 350L-4 350Z" fill="var(--road)" />
      {mark("engine", <path d="M-16 226L0 214L16 226L12 298L-12 298Z" />)}
      {mark("gearbox", <path d="M-11 306L11 306L8 346L-8 346Z" />)}
      {mark("diffuser", <rect x={-30} y={352} width={60} height={16} />)}
      <rect x={-52} y={374} width={104} height={22} rx={2} {...BODY} />
      <path d="M-52 385H52" stroke="var(--mut)" />
      {mark("rearWing", <rect x={-52} y={374} width={104} height={22} rx={2} />)}
    </>
  );
}

/** The wheels are drawn on top of it, so that their colours can be seen. */
function Covered() {
  const glass = { fill: "var(--bg)", stroke: "var(--mut)", strokeWidth: 1.5, strokeLinejoin: "round" } as const;
  return (
    <>
      <path
        d="M0 8C-34 8-62 14-74 34C-84 52-88 74-88 104C-88 134-82 150-82 180L-82 250C-82 272-88 288-88 322C-88 356-84 376-72 388C-56 398-28 400 0 400C28 400 56 398 72 388C84 376 88 356 88 322C88 288 82 272 82 250L82 180C82 150 88 134 88 104C88 74 84 52 74 34C62 14 34 8 0 8Z"
        {...BODY}
      />
      <path d="M-40 24C-46 60-48 100-50 138M40 24C46 60 48 100 50 138" fill="none" stroke="var(--mut)" />
      <path d="M-62 172C-40 146 40 146 62 172L50 204C28 194-28 194-50 204Z" {...glass} />
      <path d="M-50 296C-28 306 28 306 50 296L58 332C34 346-34 346-58 332Z" {...glass} />
      <path d="M-68 184L-56 212L-56 288L-68 312ZM68 184L56 212L56 288L68 312Z" {...glass} />
    </>
  );
}

/** The name, value and note of one tyre, outside the car. With `onChoose` it is a button. */
function TyreText(props: {
  corner: Corner;
  tyre: DrawnTyre;
  middle: number;
  on: boolean;
  onChoose?: (corner: Corner) => void;
}) {
  const { corner, tyre, middle, on, onChoose } = props;
  const side = corner[1] === "l" ? -1 : 1;
  const top = corner[0] === "f" ? 68 : 298;
  const x = middle + side * 118;
  const anchor = side < 0 ? "end" : "start";
  const line = (dy: number, size: number, text: string, quiet?: boolean) => (
    <text
      x={x}
      y={top + dy}
      textAnchor={anchor}
      style={{ font: `${size > 20 ? 600 : 400} ${size}px ${FONT}`, fill: quiet ? "var(--mut)" : "var(--ink)" }}
    >
      {text}
    </text>
  );
  const press = (event: KeyboardEvent) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    onChoose?.(corner);
  };
  return (
    <g
      {...(onChoose && {
        role: "button",
        tabIndex: 0,
        "aria-pressed": on,
        "aria-label": tyre.spoken,
        style: { cursor: "pointer" },
        onClick: () => onChoose(corner),
        onKeyDown: press,
      })}
    >
      <rect x={side < 0 ? 0 : middle + 60} y={top - 22} width={Math.max(0, middle - 60)} height={92} fill="transparent" />
      {line(0, 14, tyre.name, true)}
      {line(36, 36, tyre.value)}
      {line(58, 14, tyre.note, true)}
      {on && <rect x={side < 0 ? x - 70 : x} y={top + 66} width={70} height={4} fill="var(--me)" />}
    </g>
  );
}

function Beside({ callout, middle }: { callout: Callout; middle: number }) {
  const side = callout.side === "left" ? -1 : 1;
  const { y, edge } = PLACES[callout.at];
  const x = middle + side * 128;
  const anchor = side < 0 ? "end" : "start";
  return (
    <g>
      <line x1={middle + side * (edge + 4)} x2={x - side * 6} y1={y} y2={y} stroke="var(--mut)" />
      <text x={x} y={y - 12} textAnchor={anchor} style={{ font: `400 14px ${FONT}`, fill: "var(--mut)" }}>
        {callout.name}
      </text>
      <text
        x={x}
        y={y + 14}
        textAnchor={anchor}
        style={{ font: `600 28px ${FONT}`, fill: callout.marked ? "var(--me)" : "var(--ink)" }}
      >
        {callout.value}
      </text>
      {callout.note && (
        <text x={x} y={y + 30} textAnchor={anchor} style={{ font: `400 14px ${FONT}`, fill: "var(--ink)" }}>
          {callout.note}
        </text>
      )}
    </g>
  );
}

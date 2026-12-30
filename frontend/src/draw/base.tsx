/** What the charts and the map share: their width, the texts, and the pointer. */
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { cursor } from "./cursor";
import { clamp, type Range, type Scale } from "./scale";

export const FONT = 'Bahnschrift, "DIN Alternate", "Segoe UI", sans-serif';

/** Width of an element in pixels, 0 until it is on the page. Follows the window. */
export function useWidth(): [RefObject<HTMLDivElement>, number] {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const measure = () => {
    // A hidden element has no width. It keeps the last one.
    const now = ref.current?.clientWidth;
    if (now) setWidth(now);
  };
  // After every drawing too, so that a change of the page's columns never shows the old width.
  useLayoutEffect(measure);
  useEffect(() => {
    const observer = new ResizeObserver(measure);
    observer.observe(ref.current!);
    return () => observer.disconnect();
  }, []);
  return [ref, width];
}

/** When another part of the lap is shown, brings the mark into it. */
export function useCursorWithin([from, to]: Range): void {
  useLayoutEffect(() => {
    cursor.set(clamp(cursor.get(), from, to));
  }, [from, to]);
}

export const calm = (): boolean => matchMedia("(prefers-reduced-motion: reduce)").matches;

/** The place of the pointer inside an element, in its pixels. */
export function placeIn(element: Element, event: { clientX: number; clientY: number }): [number, number] {
  const box = element.getBoundingClientRect();
  return [event.clientX - box.left, event.clientY - box.top];
}

export function Header({ title, children, hint }: { title?: string; children?: ReactNode; hint?: string }) {
  return (
    <div
      style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0 16px", marginBottom: 6, fontSize: 14 }}
    >
      {title && <h3 style={{ margin: 0, font: `600 16px ${FONT}` }}>{title}</h3>}
      {children}
      {hint && <span style={{ marginLeft: "auto", color: "var(--mut)" }}>{hint}</span>}
    </div>
  );
}

/** The name of a line with a short piece of it. */
export function Swatch({ colour, dashed, name }: { colour: string; dashed?: boolean; name: string }) {
  return (
    <>
      <svg width={22} height={6} aria-hidden="true">
        <path d="M0 3H22" stroke={colour} strokeWidth={3} strokeDasharray={dashed ? "6 4" : undefined} />
      </svg>
      <span style={{ color: "var(--mut)" }}>{name}</span>
    </>
  );
}

export function Ticks(props: {
  ticks: number[];
  y: Scale;
  left: number;
  right: number;
  format: (value: number) => string;
}) {
  const { y, left, right, format } = props;
  // A tick whose text would cover an earlier one is left out.
  const ticks: number[] = [];
  for (const tick of props.ticks)
    if (ticks.every((other) => Math.abs(y.toPixel(other) - y.toPixel(tick)) >= 13)) ticks.push(tick);
  return (
    <>
      {ticks.map((tick) => (
        <g key={tick}>
          <line x1={left} x2={right} y1={y.toPixel(tick)} y2={y.toPixel(tick)} stroke="var(--line)" />
          <Label x={left - 8} y={y.toPixel(tick) + 4} anchor="end">
            {format(tick)}
          </Label>
        </g>
      ))}
    </>
  );
}

/** A quiet text in a drawing. */
export function Label(props: {
  x: number;
  y: number;
  anchor?: "start" | "middle" | "end";
  size?: number;
  bold?: boolean;
  children: ReactNode;
}) {
  const { bold, size = 12 } = props;
  return (
    <text
      x={props.x}
      y={props.y}
      textAnchor={props.anchor}
      style={{ font: `${bold ? 700 : 400} ${size}px ${FONT}`, fill: bold ? "var(--ink)" : "var(--mut)" }}
    >
      {props.children}
    </text>
  );
}

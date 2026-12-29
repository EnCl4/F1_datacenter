/**
 * The circuit with every car on it, north up, and the yellow parts (R3.3). The cars move at
 * the speed of the screen between two messages (D3).
 */
import { useMemo, useRef } from "react";
import { useWidth } from "../../draw/base";
import { known } from "../../live/types";
import { between, set, useFrames, useLive, useStore, write } from "./common";
import { nameOf, shortName } from "./words";

/** The shape has a point every so many metres, from the line on. */
const STEP_M = 8;
/** The height of a name, with a little air. */
const NAME_PX = 16;

export function Circuit({ height }: { height: number }) {
  const [host, width] = useWidth();
  const shape = useLive((s) => s.data.drive?.shape ?? null);
  const length = useLive((s) => s.data.drive?.length_m ?? null);
  const parts = useLive((s) => s.data.race?.yellow_parts ?? null);
  const count = useLive((s) => s.data.fast?.cars.length ?? 0);
  const me = useLive((s) => s.data.drive?.me ?? null);
  useStore();
  const svg = useRef<SVGSVGElement>(null);
  const places = useRef<Record<string, string>>({});

  /** Metres of the world to pixels: the shape, or without one the cars. */
  const view = useMemo(() => {
    if (!shape || shape.length < 3 || !width) return null;
    const xs = shape.map((p) => p[0]);
    const zs = shape.map((p) => p[1]);
    const [a, b, c, d] = [Math.min(...xs), Math.max(...xs), Math.min(...zs), Math.max(...zs)];
    const scale = Math.min((width - 50) / (b - a || 1), (height - 30) / (d - c || 1));
    const x = (v: number) => width / 2 + (v - (a + b) / 2) * scale;
    const y = (v: number) => height / 2 + (v - (c + d) / 2) * scale;
    const road = "M" + shape.map((p) => `${x(p[0]).toFixed(1)} ${y(p[1]).toFixed(1)}`).join("L") + "Z";
    return { x, y, road, shape };
  }, [shape, width, height]);

  const yellow = useMemo(() => {
    if (!view || !parts || !known(length)) return "";
    const at = (metre: number) => {
      const n = view.shape.length;
      const i = Math.max(0, Math.min(n - 1, Math.floor(metre / STEP_M)));
      const from = view.shape[i];
      const to = view.shape[(i + 1) % n];
      const long = i === n - 1 ? length - i * STEP_M : STEP_M;
      const f = Math.max(0, Math.min(1, (metre - i * STEP_M) / (long || STEP_M)));
      return `${view.x(from[0] + (to[0] - from[0]) * f).toFixed(1)} ${view.y(from[1] + (to[1] - from[1]) * f).toFixed(1)}`;
    };
    return parts
      .map(([from, to]) => {
        const points = [at(from)];
        for (let m = (Math.floor(from / STEP_M) + 1) * STEP_M; m < to; m += STEP_M) points.push(at(m));
        points.push(at(to));
        return "M" + points.join("L");
      })
      .join(" ");
  }, [view, parts, length]);

  const start = useMemo(() => {
    if (!view) return null;
    const [x1, y1] = [view.x(view.shape[0][0]), view.y(view.shape[0][1])];
    const [dx, dy] = [view.x(view.shape[1][0]) - x1, view.y(view.shape[1][1]) - y1];
    const long = Math.hypot(dx, dy) || 1;
    return { x1: x1 - (dy / long) * 8, y1: y1 + (dx / long) * 8, x2: x1 + (dy / long) * 8, y2: y1 - (dx / long) * 8 };
  }, [view]);

  useFrames((store, now) => {
    const element = svg.current;
    const { fast, race, drive } = store.data;
    if (!element || !view || !fast) return;
    const share = between(store, now);
    const mine = drive?.me ?? null;
    const names: { from: number; to: number; y: number }[] = [];
    for (const car of element.querySelectorAll<SVGGElement>("[data-car]")) {
      const i = Number(car.dataset.car);
      const to = fast.cars[i];
      if (!to || !known(to[0]) || !known(to[1]) || race?.cars[i]?.out) {
        set(car, "visibility", "hidden");
        continue;
      }
      const from = store.before?.cars[i];
      let x = to[0];
      let z = to[1];
      if (from && known(from[0]) && known(from[1])) {
        x = from[0] + (to[0] - from[0]) * share;
        z = from[1] + (to[1] - from[1]) * share;
      }
      const [px, py] = [view.x(x), view.y(z)];
      set(car, "visibility", "visible");
      set(car, "transform", `translate(${px.toFixed(1)} ${py.toFixed(1)})`);
      const [circle, label] = car.children as unknown as [SVGCircleElement, SVGTextElement];
      const pos = race?.cars[i]?.pos;
      const near = i !== mine && known(pos) && known(fast.pos) && Math.abs(pos - fast.pos) === 1;
      if (i !== mine) set(circle, "fill", near ? "var(--ink)" : "var(--pan)");
      const name = near ? shortName(nameOf(store.data, i)) : "";
      if (places.current[i] !== name) {
        write(label, name);
        places.current[i] = name;
        car.dataset.width = name ? String(label.getComputedTextLength()) : "0";
      }
      // At the right edge the name goes to the left of the car, so that it isn't cut off.
      const wide = Number(car.dataset.width ?? 0);
      const left = px + 12 + wide > width - 4;
      set(label, "x", left ? -12 : 12);
      set(label, "text-anchor", left ? "end" : "start");
      // Two rivals can be side by side: the second name then goes to the other side of its car.
      const box = { from: left ? px - 12 - wide : px + 12, to: left ? px - 12 : px + 12 + wide };
      const free = (y: number) =>
        !names.some((n) => box.from < n.to + 4 && n.from < box.to + 4 && Math.abs(n.y - (py + y)) < NAME_PX);
      const sides = py < 28 ? [20, 20 + NAME_PX] : [-10, 20, 20 + NAME_PX];
      const y = sides.find(free) ?? sides[0];
      if (name) names.push({ ...box, y: py + y });
      set(label, "y", y);
    }
  });

  // The driver is drawn last, over the others.
  const cars = Array.from({ length: count }, (_, i) => i).sort((a, b) => Number(a === me) - Number(b === me));
  return (
    <section className="pan">
      <h2>Circuit</h2>
      <div ref={host} className="map" style={{ height }}>
        {view && start ? (
          <svg ref={svg} width={width} height={height} role="img" aria-label="Circuit with every car">
            <path data-part="road" d={view.road} fill="none" stroke="var(--road)" strokeWidth="9" strokeLinejoin="round" />
            <path data-part="yellow" d={yellow || "M0 0"} fill="none" stroke="var(--yellow)" strokeWidth="15" strokeLinecap="round" />
            <line {...start} stroke="var(--ink)" strokeWidth="3" />
            {cars.map((i) => (
              <g key={i} data-car={i} visibility="hidden">
                <circle r={i === me ? 8 : 5} fill={i === me ? "var(--me)" : "var(--pan)"} stroke={i === me ? "var(--pan)" : "var(--ink)"} strokeWidth="2" />
                <text className="carname" x="12" y="-10" />
              </g>
            ))}
          </svg>
        ) : (
          <p className="m">The circuit is drawn after your first full lap.</p>
        )}
      </div>
    </section>
  );
}

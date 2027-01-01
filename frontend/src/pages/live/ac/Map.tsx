/** The circuit with the driver, and the names of its corners where there is room (R3.10). */
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { cornerNames, mapView } from "../../../live/ac";
import { known } from "../../../live/types";
import { set, useLive, useWrite } from "../common";

/** Width and height of an element, 0 until it is on the page. */
function useSize() {
  const ref = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const measure = () => {
    const box = ref.current;
    // A hidden element has no size. It keeps the last one.
    if (box?.clientWidth && (box.clientWidth !== size.width || box.clientHeight !== size.height)) {
      setSize({ width: box.clientWidth, height: box.clientHeight });
    }
  };
  useLayoutEffect(measure);
  const latest = useRef(measure);
  latest.current = measure;
  useEffect(() => {
    const observer = new ResizeObserver(() => latest.current());
    observer.observe(ref.current!);
    return () => observer.disconnect();
  }, []);
  return [ref, size] as const;
}

export function Circuit() {
  const [host, { width, height }] = useSize();
  const shape = useLive((s) => s.ac.drive?.shape ?? null);
  const closed = useLive((s) => s.ac.drive?.shape_closed === true);
  const corners = useLive((s) => s.ac.drive?.corners ?? null);
  const length = useLive((s) => s.ac.drive?.length_m ?? null);
  const view = useMemo(() => mapView(shape, closed, width, height), [shape, closed, width, height]);
  const names = useMemo(
    () => (view ? cornerNames(corners, length, view, closed, width, height) : []),
    [view, corners, length, closed, width, height],
  );
  const car = useRef<SVGCircleElement>(null);
  useWrite((store) => {
    const dot = car.current;
    if (!dot || !view) return;
    const x = store.ac.fast?.x;
    const z = store.ac.fast?.z;
    const here = known(x) && known(z);
    set(dot, "visibility", here ? "visible" : "hidden");
    if (here) set(dot, "transform", `translate(${view.x(x).toFixed(1)} ${view.y(z).toFixed(1)})`);
  });
  return (
    <section className="pan">
      <div className="l">Circuit</div>
      <div ref={host} className="ac-map">
        {view ? (
          <svg width={width} height={height} role="img" aria-label="Circuit with your car">
            <path data-part="road" d={view.path} fill="none" stroke="var(--road)" strokeWidth="9" strokeLinejoin="round" strokeLinecap="round" />
            {names.map((n) => (
              <text key={`${n.name} ${n.x} ${n.y}`} x={n.x} y={n.y} textAnchor={n.anchor}>
                {n.name}
              </text>
            ))}
            <circle ref={car} data-v="car" r="10" fill="var(--me)" stroke="var(--pan)" strokeWidth="3" visibility="hidden" />
          </svg>
        ) : (
          <p className="m">The map comes after your first full lap.</p>
        )}
      </div>
      <div className="m ac-legend">
        <span aria-hidden="true">●</span> you
      </div>
    </section>
  );
}

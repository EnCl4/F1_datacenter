/**
 * The ring: once around is one lap of time, clockwise is ahead, the driver at the top. It
 * shows where the driver comes back after a stop (R4.15).
 */
import { useRef } from "react";
import { MISSING, number } from "../../format";
import { ring, type Neighbour, type Ring as Drawn } from "../../live/forecast";
import type { LiveStore } from "../../live/stream";
import { known, safetyCarOut } from "../../live/types";
import { between, set, useFrames, useLive, useStore, write } from "./common";
import { nameOf, shortName } from "./words";

const WIDTH = 312;
const HEIGHT = 296;
const CX = WIDTH / 2;
const CY = HEIGHT / 2;
const RADIUS = 112;
/** Cars that are close are drawn on the ring, outside it and inside it. */
const LANES = [0, 18, -18];
const TURN = 2 * Math.PI;

const at = (angle: number, radius: number): [number, number] => [
  CX + radius * Math.sin(angle),
  CY - radius * Math.cos(angle),
];

/** From one angle to another the short way. */
const towards = (from: number, to: number, share: number) =>
  from + ((((to - from) % TURN) + TURN + Math.PI) % TURN - Math.PI) * share;

const planned = (store: LiveStore): number | null => {
  const lap = store.data.fast?.lap;
  return store.plan && known(lap) && store.plan.lap >= lap && !store.data.fast?.pit
    ? store.plan.lap
    : null;
};

function title(store: LiveStore, drawn: Drawn | null): string {
  if (!drawn?.landing) return "Gaps around you now";
  const lap = planned(store);
  return lap === null ? "If you stopped now" : `If you stop on lap ${lap}`;
}

/** The middle of the ring: the place after the stop, or why there is none. */
function middle(store: LiveStore, drawn: Drawn | null): [string, string, string, string] {
  if (!drawn) return ["Not known", "A full lap of yours is needed first", "", ""];
  const state = store.data;
  const landing = drawn.landing;
  if (!landing) {
    if (safetyCarOut(state)) return ["Safety car", "cost of a stop not known", "", ""];
    if ((state.fast?.pit ?? 0) > 0) return ["In the pits", "your place moves live", "", ""];
    const game = state.race?.game_rejoin;
    return [
      "Not known",
      "what a stop costs here",
      known(game) && game > 0 ? `the game says P${game}` : "",
      "",
    ];
  }
  const { pos, ahead, behind, loss_s } = landing.forecast;
  const next = (car: Neighbour | null, words: string) =>
    car
      ? `${number(car.gap_s, 1)} s ${words} ${shortName(nameOf(state, car.car))}${car.laps ? " (lapped)" : ""}`
      : "";
  return [
    `P${pos ?? MISSING}`,
    next(ahead, "behind"),
    next(behind, "ahead of"),
    known(loss_s) ? `after ${number(loss_s, 1)} s in the pits` : "",
  ];
}

export function Ring() {
  const cars = useLive((s) => s.data.drive?.cars.length ?? 0);
  useStore();
  const svg = useRef<SVGSVGElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const kept = useRef<{ now: Drawn | null; before: Drawn | null; of: string }>({
    now: null,
    before: null,
    of: "",
  });

  useFrames((store, now) => {
    const element = svg.current;
    if (!element) return;
    const data = store.data;
    // Worked out once per message; between two, only the cars move.
    const of = `${data.fast?.t} ${data.race?.cars.length} ${store.plan?.lap} ${data.race?.safety_car} ${data.race?.loss?.s} ${store.fast_at}`;
    if (of !== kept.current.of) {
      kept.current = { now: ring(data, planned(store), RADIUS), before: kept.current.now, of };
    }
    const { now: drawn, before } = kept.current;
    write(heading.current, title(store, drawn));
    const part = (name: string) => element.querySelector(`[data-part="${name}"]`)!;
    const [big, one, two, three] = middle(store, drawn);
    write(part("big"), big);
    set(part("big"), "class", drawn?.landing ? "placed" : "word");
    write(part("one"), one);
    write(part("two"), two);
    write(part("three"), three);

    const shown = new Set<number>();
    const share = between(store, now);
    for (const car of drawn?.cars ?? []) {
      const dot = element.querySelector(`[data-car="${car.car}"]`);
      if (!dot) continue;
      shown.add(car.car);
      const old = before?.cars.find((c) => c.car === car.car);
      const angle = old ? towards(old.angle, car.angle, share) : car.angle;
      const [x, y] = at(angle, RADIUS + LANES[car.lane]);
      set(dot, "visibility", "visible");
      set(dot, "transform", `translate(${x.toFixed(1)} ${y.toFixed(1)})`);
      set(dot.children[0], "fill", car.next ? "var(--ink)" : "var(--pan)");
      set(dot.children[1], "class", car.next ? "no inv" : "no");
      write(dot.children[1], String(car.pos ?? ""));
    }
    for (const dot of element.querySelectorAll<SVGGElement>("[data-car]")) {
      if (!shown.has(Number(dot.dataset.car))) set(dot, "visibility", "hidden");
    }

    const lap_s = drawn?.lap_s ?? null;
    let ticks = "";
    for (let s = 10; lap_s !== null && s < lap_s - 4; s += 10) {
      const angle = (-s / lap_s) * TURN;
      ticks += `M${at(angle, RADIUS - 8)}L${at(angle, RADIUS - 3)}`;
    }
    set(part("ticks"), "d", ticks || "M0 0");

    const landing = drawn?.landing ?? null;
    set(part("landing"), "visibility", landing ? "visible" : "hidden");
    let arc = "M0 0";
    if (landing) {
      // From the driver backwards to where the driver comes back.
      const angle = landing.angle;
      const back = (TURN - angle) % TURN;
      const [x, y] = at(angle, RADIUS);
      arc = `M${CX} ${CY - RADIUS}A${RADIUS} ${RADIUS} 0 ${back > Math.PI ? 1 : 0} 0 ${x} ${y}`;
      set(part("landing"), "transform", `translate(${x.toFixed(1)} ${y.toFixed(1)})`);
    }
    set(part("arc"), "d", arc);
    write(part("me"), drawn?.me.pos ? String(drawn.me.pos) : "");
    set(part("me-dot"), "visibility", drawn ? "visible" : "hidden");
  });

  return (
    <section className="pan">
      <h2 ref={heading} />
      <svg ref={svg} viewBox={`0 0 ${WIDTH} ${HEIGHT}`} className="ring" role="img" aria-label="Every car on a circle of one lap of time">
        <circle cx={CX} cy={CY} r={RADIUS} fill="none" stroke="var(--road)" strokeWidth="7" />
        <path data-part="ticks" stroke="var(--mut)" strokeWidth="1.5" />
        <path data-part="arc" fill="none" stroke="var(--me)" strokeWidth="7" opacity="0.45" />
        {Array.from({ length: cars }, (_, i) => (
          <g key={i} data-car={i} visibility="hidden">
            <circle r="9" fill="var(--pan)" stroke="var(--ink)" strokeWidth="1.5" />
            <text className="no" y="3.5" textAnchor="middle" />
          </g>
        ))}
        <text className="q small" x={WIDTH} y="12" textAnchor="end">ahead of you ↷</text>
        <text className="q small" x="0" y="12">↶ behind you</text>
        <g data-part="me-dot" transform={`translate(${CX} ${CY - RADIUS})`}>
          <circle r="11" fill="var(--me)" stroke="var(--pan)" strokeWidth="2" />
          <text data-part="me" className="no inv" y="4" textAnchor="middle" />
        </g>
        <g data-part="landing" visibility="hidden">
          <circle r="11" fill="var(--pan)" stroke="var(--me)" strokeWidth="4" />
        </g>
        <text data-part="big" x={CX} y={CY - 14} textAnchor="middle" />
        <text data-part="one" className="line" x={CX} y={CY + 10} textAnchor="middle" />
        <text data-part="two" className="line" x={CX} y={CY + 28} textAnchor="middle" />
        <text data-part="three" className="q small" x={CX} y={CY + 48} textAnchor="middle" />
      </svg>
    </section>
  );
}

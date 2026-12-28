import { useLayoutEffect, useMemo, useRef, useState } from "react";
import type { LapTrace, Zone } from "../calls";
import { lapTime, metres, number } from "../format";
import { cursor } from "./cursor";
import { boxOf, fit, placeNumbers, type Offset } from "./geometry";
import {
  directionAt, edgeArrow, gapAt, gapText, inside, makeLine, metreAt, nextZone, previousZone, stretches, turnTo,
  valueBetween, zoneAt, type Line, type Rect, type Stretch,
} from "./replayed";
import { byMetre, clamp, valueAt, type Range } from "./scale";

export interface ReplayProps {
  lap: LapTrace;
  reference: LapTrace | null;
  zones: Zone[];
  /** The metres to replay. */
  range: Range;
  /** Used inside sentences: "12 m behind your best lap". */
  names: { lap: string; reference: string };
  /** Where each lap starts to brake in the zones, as the server found it. `null` has no mark. */
  brakes?: { lap: readonly (number | null)[]; reference: readonly (number | null)[] };
}

const SPEEDS = [0.25, 0.5, 1, 2];
const CAR = "M0-11L8 8L0 4L-8 8Z";
const OUTLINE = "M0-18L13 14L0 7L-13 14Z";
const SIGN = 15;
/** The small circuit in the corner. */
const SMALL = { width: 170, height: 190 };
/** Room for the boxes at the left while the whole circuit is shown. */
const COLUMN = 280;
const TRAIL_MS = 1500;
/** The pictures of the first seconds are counted; too few, and the trails are left out. */
const MEASURED_MS = 3000;
const FEWEST_PER_SECOND = 50;

/** One lap: where the car is, and what the driver does there. */
interface Car {
  line: Line;
  speed: Float64Array;
  gear: Float64Array;
  throttle: Float64Array;
  brake: Float64Array;
}

function makeCar(lap: LapTrace, other: LapTrace | null): Car | null {
  const line = makeLine(lap.channels, other?.channels);
  if (!line) return null;
  const { distance_m, speed_kph, gear, throttle, brake } = lap.channels;
  const [v, g, t, b] = [speed_kph, gear, throttle, brake].map((values) => byMetre(distance_m, values));
  return { line, speed: v, gear: g, throttle: t, brake: b };
}

/** The road in metres, one point every 4 m. That is exact to 20 cm in the tightest corner. */
function roadPath({ x, z }: Line, from: number, to: number): string {
  let d = "";
  const end = Math.min(x.length - 1, Math.floor(to));
  for (let i = Math.max(0, Math.ceil(from)); i <= end; i = i < end ? Math.min(end, i + 4) : i + 1)
    d += `${d ? "L" : "M"}${x[i].toFixed(1)} ${z[i].toFixed(1)}`;
  return d;
}

const degrees = (radians: number) => (radians * 180) / Math.PI;

/** Writes only what is new, so that a picture costs as little as possible. */
const set = (element: Element, name: string, value: string | number) => {
  const text = String(value);
  if (element.getAttribute(name) !== text) element.setAttribute(name, text);
};
const write = (element: Element, text: string) => {
  if (element.textContent !== text) element.textContent = text;
};

const gearName = (gear: number | null) =>
  gear === null ? "" : gear > 0 ? `Gear ${number(gear)}` : gear < 0 ? "Reverse" : "Neutral";

/** Where a lap starts to brake: yours at the right of the road, the reference at the left. */
interface Mark {
  metre: number;
  side: number;
}

interface Player {
  toggle(): void;
  jump(way: 1 | -1): void;
  /** Draws again after a change of the buttons. `snap` turns the camera at once. */
  refresh(snap: boolean): void;
  repeat(): void;
}

/**
 * Your car driven again, and the reference at the same moment after the start line (design
 * 5.5). It is the only view by time: the difference in seconds is still the one at the
 * place where your car is. React draws the buttons; the pictures are made without it.
 */
export function Replay({ lap, reference, zones, range, names, brakes }: ReplayProps) {
  const [from, to] = range;
  const cars = useMemo(() => {
    const you = makeCar(lap, reference);
    return { you, other: reference && makeCar(reference, lap) };
  }, [lap, reference]);
  const { you, other } = cars;
  const start = you ? Math.max(from, you.line.known[0]) : 0;
  const end = you ? Math.min(to, you.line.known[1]) : 0;
  // A page may make its list again while nothing in it changes. That mustn't stop the replay.
  const zoneKey = zones.map((zone) => [zone.number, zone.start_m, zone.slowest_m, zone.end_m].join()).join(" ");
  const parts = useMemo(() => stretches(zones, [start, end]), [zoneKey, start, end]);
  const signs = useMemo(
    () => zones.filter((zone) => zone.slowest_m >= start && zone.slowest_m <= end),
    [zoneKey, start, end],
  );

  // The road is the way of the reference, unless that lap ends early.
  const road = you && other && other.line.x.length > you.line.x.length - 5 ? other.line : you?.line;
  const isPart = !!road && (from > 0 || to < road.x.length - 1);
  const marks = [
    ...(brakes?.lap ?? []).map((metre) => ({ metre, side: 1 })),
    ...((other && brakes?.reference) || []).map((metre) => ({ metre, side: -1 })),
  ].filter((mark): mark is Mark => mark.metre !== null && mark.metre >= start && mark.metre <= end);

  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [repeat, setRepeat] = useState(isPart);
  const [follow, setFollow] = useState(true);
  // A part is chosen to look at it several times, so it repeats until that is switched off.
  const shownPart = isPart ? `${from} ${to}` : "";
  const [lastPart, setLastPart] = useState(shownPart);
  if (shownPart !== lastPart) {
    setLastPart(shownPart);
    setRepeat(isPart);
  }
  const settings = { speed, follow, repeat, name: names.reference, parts, marks };
  const latest = useRef(settings);
  latest.current = settings;
  const host = useRef<HTMLDivElement>(null);
  const player = useRef<Player | null>(null);
  const repeated = useRef<Stretch | null>(null);

  const small = useMemo(() => {
    if (!road) return null;
    const box = boxOf({ x: road.x, y: road.z }, [0, road.x.length - 1]);
    return fit(box, SMALL.width, SMALL.height, { left: 15, right: 15, y: 13 });
  }, [road]);
  const usable = !!you && (!reference || !!other) && end - start >= 1;

  useLayoutEffect(() => {
    if (!usable || !you || !road || !small || !host.current) return;
    const root = host.current;
    const part = (name: string) => root.querySelector(`[data-part="${name}"]`)!;
    const stage = part("stage") as HTMLElement;
    const [world, corner, words, speedText, gear, throttle, brake] = [
      "world", "small", "words", "speed", "gear", "throttle", "brake",
    ].map(part);
    const big = part("big") as HTMLElement;
    const [edges, roads, startLine] = ["edge", "road", "start"].map((name) => [
      ...root.querySelectorAll(`[data-part="${name}"]`),
    ]);
    const [yourCar, yourTrail, yourDot] = ["car", "trail", "dot"].map(part);
    const slider = part("slider") as HTMLInputElement;
    const boxes = [...root.querySelectorAll(".hud")];
    const them = other && {
      ...other,
      ...Object.fromEntries(
        ["car", "trail", "dot", "speed", "gear", "throttle", "brake"].map((name) => [`${name}El`, part(`their-${name}`)]),
      ) as Record<`${"car" | "trail" | "dot" | "speed" | "gear" | "throttle" | "brake"}El`, Element>,
      bracket: part("bracket"),
      arrow: part("arrow"),
    };

    const line = you.line;
    const whole = { x: road.x, y: road.z };
    const box = boxOf(whole, [start, end]);
    const [startMs, endMs] = [valueBetween(line.time, start), valueBetween(line.time, end)];
    const onSmall = (car: Line, metre: number) => {
      const x = small.left + valueBetween(car.x, metre) * small.perMetre;
      const y = small.top + valueBetween(car.z, metre) * small.perMetre;
      return `translate(${x.toFixed(1)} ${y.toFixed(1)})`;
    };

    let now = startMs;
    let heading: number | null = null;
    let frame = 0;
    let moving = false; // this replay moves the cursor itself
    let trails = true;
    const measured = { pictures: 0, time: 0, done: false };
    let size = { width: 0, height: 0 };
    let hidden: Rect[] = []; // what the boxes cover
    // Beside the whole circuit, the numbers keep their place while the cars drive.
    let settled: { width: number; height: number; offsets: Offset[] } | null = null;

    const measure = () => {
      size = { width: stage.clientWidth, height: stage.clientHeight };
      const at = stage.getBoundingClientRect();
      hidden = boxes.map((box) => {
        const r = box.getBoundingClientRect();
        return { left: r.left - at.left, right: r.right - at.left, top: r.top - at.top, bottom: r.bottom - at.top };
      });
    };

    /** Brings the camera nearer to where the car points. Without `passed` it is there at once. */
    const turnCamera = (metre: number, passed: number | null) => {
      const goal = directionAt(line, metre);
      if (heading === null || passed === null) heading = goal;
      else heading += turnTo(heading, goal) * (1 - Math.exp(-passed / 130));
      return heading;
    };

    const paint = (metre: number, passed: number | null) => {
      const { width, height } = size;
      if (!width) return;
      const { follow, name } = latest.current;

      // The camera
      let perMetre: number, turn: number, atX: number, atY: number, midX: number, midY: number;
      if (follow) {
        perMetre = (height * 0.62) / 250;
        turn = -Math.PI / 2 - turnCamera(metre, passed);
        [atX, atY] = [width / 2, height * 0.68];
        [midX, midY] = [valueBetween(line.x, metre), valueBetween(line.z, metre)];
      } else {
        heading = null;
        const wide = Math.max(1, box[1] - box[0]);
        const high = Math.max(1, box[3] - box[2]);
        // A short part isn't shown larger than while following the car.
        perMetre = Math.min((width - COLUMN - 90) / wide, (height - 100) / high, (height * 0.62) / 250);
        turn = 0;
        [atX, atY] = [COLUMN + (width - COLUMN) / 2, height / 2];
        [midX, midY] = [(box[0] + box[1]) / 2, (box[2] + box[3]) / 2];
      }
      const [cos, sin] = [Math.cos(turn), Math.sin(turn)];
      const pixel = (x: number, z: number): [number, number] => [
        atX + ((x - midX) * cos - (z - midY) * sin) * perMetre,
        atY + ((x - midX) * sin + (z - midY) * cos) * perMetre,
      ];
      const place = (car: Line, at: number) => pixel(valueBetween(car.x, at), valueBetween(car.z, at));
      set(
        world,
        "transform",
        `translate(${atX} ${atY}) scale(${perMetre}) rotate(${degrees(turn).toFixed(3)}) translate(${-midX} ${-midY})`,
      );
      const roadWidth = Math.max(15, 9 / perMetre);
      for (const path of roads) set(path, "stroke-width", roadWidth);
      for (const path of edges) set(path, "stroke-width", roadWidth + 3 / perMetre);
      for (const path of startLine) set(path, "stroke-width", 3 / perMetre);

      // Where braking starts: from the middle of the road to beside it
      const bars = part("marks").children;
      latest.current.marks.forEach(({ metre, side }, i) => {
        const [x, y] = place(road, metre);
        const angle = degrees(directionAt(road, metre) + turn) + (side < 0 ? 180 : 0);
        set(bars[i], "transform", `translate(${x.toFixed(1)} ${y.toFixed(1)}) rotate(${angle.toFixed(1)})`);
        set(bars[i], "height", ((roadWidth * perMetre) / 2 + 10).toFixed(1));
      });

      // The zone numbers
      if (!follow && (settled?.width !== width || settled.height !== height)) {
        const pixels = { x: new Float64Array(whole.x.length), y: new Float64Array(whole.x.length) };
        for (let i = 0; i < whole.x.length; i++) [pixels.x[i], pixels.y[i]] = pixel(whole.x[i], whole.y[i]);
        const spots = signs.map((zone) => Math.min(zone.slowest_m, whole.x.length - 1));
        const headings = new Float64Array(whole.x.length);
        for (const spot of spots) headings[spot] = directionAt(road, spot);
        const room = { width, height, radius: SIGN, line: roadWidth * perMetre };
        settled = { width, height, offsets: placeNumbers(pixels, headings, spots, room) };
      }
      const numbers = part("signs").children;
      signs.forEach((zone, i) => {
        let [x, y] = pixel(valueBetween(whole.x, zone.slowest_m), valueBetween(whole.y, zone.slowest_m));
        if (follow) {
          // On the outside of the corner.
          const way = directionAt(road, zone.slowest_m) + turn;
          const bend = turnTo(directionAt(road, zone.slowest_m - 60), directionAt(road, zone.slowest_m + 60));
          const far = ((roadWidth * perMetre) / 2 + SIGN + 11) * (bend > 0 ? -1 : 1);
          x += -Math.sin(way) * far;
          y += Math.cos(way) * far;
        } else {
          x += settled!.offsets[i][0];
          y += settled!.offsets[i][1];
        }
        set(numbers[i], "transform", `translate(${x.toFixed(1)} ${y.toFixed(1)})`);
      });

      // The cars
      const put = (element: Element, car: Line, at: number) => {
        const [x, y] = place(car, at);
        const angle = degrees(directionAt(car, at) + turn) + 90;
        set(element, "transform", `translate(${x.toFixed(2)} ${y.toFixed(2)}) rotate(${angle.toFixed(2)})`);
        return [x, y] as [number, number];
      };
      const trail = (element: Element, car: Line, at: number) => {
        set(element, "display", trails ? "inline" : "none");
        if (!trails) return;
        const first = metreAt(car, now - TRAIL_MS);
        let d = "";
        for (let i = 0; i <= 14; i++) {
          const [x, y] = place(car, first + ((at - first) * i) / 14);
          d += `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`;
        }
        set(element, "d", d);
      };
      const drives = (car: Car, at: number, on: { speed: Element; gear: Element; throttle: Element; brake: Element }) => {
        write(on.speed, number(valueBetween(car.speed, at)));
        write(on.gear, gearName(valueAt(car.gear, at)));
        for (const pedal of ["throttle", "brake"] as const) {
          const share = valueBetween(car[pedal], at);
          set(on[pedal], "transform", `scale(${Number.isNaN(share) ? 0 : clamp(share, 0, 1).toFixed(3)} 1)`);
        }
      };
      const mine = put(yourCar, line, metre);
      trail(yourTrail, line, metre);
      set(yourDot, "transform", onSmall(line, metre));
      drives(you, metre, { speed: speedText, gear, throttle, brake });
      corner.toggleAttribute("hidden", !follow);

      if (them) {
        const at = metreAt(them.line, now);
        const theirs = put(them.carEl, them.line, at);
        trail(them.trailEl, them.line, at);
        set(them.dotEl, "transform", onSmall(them.line, at));
        drives(them, at, { speed: them.speedEl, gear: them.gearEl, throttle: them.throttleEl, brake: them.brakeEl });

        const picture = { left: 0, top: 0, right: width, bottom: height };
        const covered = hidden.some((box, i) => (follow || boxes[i] !== corner) && inside(box, ...theirs));
        const seen = inside(picture, ...theirs) && !covered;
        set(them.arrow, "display", seen ? "none" : "inline");
        if (!seen) {
          // Between the boxes at the left and the small circuit at the right.
          const free = { left: COLUMN + 12, top: 30, right: width - (follow ? SMALL.width + 42 : 30), bottom: height - 30 };
          const { x, y, angle } = edgeArrow(free, mine, theirs);
          set(them.arrow, "transform", `translate(${x.toFixed(1)} ${y.toFixed(1)}) rotate(${degrees(angle).toFixed(1)})`);
        }
        // Between the cars, beside the road. On the whole circuit it would lie on other corners.
        let d = "";
        if (follow && seen && Math.hypot(theirs[0] - mine[0], theirs[1] - mine[1]) >= 3) {
          const across = directionAt(line, metre) + turn;
          const beside = ([x, y]: [number, number], far: number) =>
            `${(x - Math.sin(across) * far).toFixed(1)} ${(y + Math.cos(across) * far).toFixed(1)}`;
          d = `M${beside(mine, 20)}L${beside(mine, 30)}L${beside(theirs, 30)}L${beside(theirs, 20)}`;
        }
        set(them.bracket, "d", d);

        const gap = gapAt(line, them.line, metre);
        const [time, text] = gapText(gap, at - metre, name, at >= them.line.known[1]);
        write(big, time);
        write(words, text);
        const level = gap === null || Math.abs(gap) < 5;
        big.style.color = level ? "" : gap > 0 ? "var(--loss)" : "var(--gain)";
      } else {
        write(big, now < 1 ? "0:00.000" : lapTime(now));
      }
      slider.value = String(metre);
      if (!frame) set(slider, "aria-valuetext", metres(metre));
    };

    const moveTo = (ms: number, passed: number | null) => {
      now = clamp(ms, startMs, endMs);
      const metre = clamp(metreAt(line, now), start, end);
      moving = true;
      cursor.set(metre);
      moving = false;
      paint(metre, passed);
    };
    const place = () => clamp(cursor.get(), start, end);
    const goTo = (metre: number) => moveTo(valueBetween(line.time, clamp(metre, start, end)), null);

    const stop = () => {
      cancelAnimationFrame(frame);
      frame = 0;
      setPlaying(false);
    };
    const play = () => {
      if (now >= endMs) goTo(repeated.current?.from ?? start);
      let before: number | null = null;
      const picture = (time: number) => {
        const passed = before === null ? 0 : time - before;
        if (before !== null && !measured.done) {
          measured.pictures++;
          measured.time += passed;
          if (measured.time >= MEASURED_MS) {
            measured.done = true;
            trails = (measured.pictures * 1000) / measured.time >= FEWEST_PER_SECOND;
          }
        }
        before = time;
        const next = now + passed * latest.current.speed;
        const zone = repeated.current;
        if (zone && next >= valueBetween(line.time, zone.to)) goTo(zone.from);
        else moveTo(next, passed * Math.max(1, latest.current.speed));
        if (now >= endMs) return stop();
        frame = requestAnimationFrame(picture);
      };
      frame = requestAnimationFrame(picture);
      setPlaying(true);
    };

    /** What repeats: the chosen part, or else the zone at a place. */
    const around = (metre: number): Stretch | null =>
      isPart ? { number: 0, from: start, to: end } : (zoneAt(latest.current.parts, metre) ?? null);
    const jump = (way: 1 | -1) => {
      const zone = (way > 0 ? nextZone : previousZone)(latest.current.parts, place());
      if (!zone) return;
      if (repeated.current) repeated.current = around(zone.from);
      goTo(zone.from);
    };
    player.current = {
      toggle: () => (frame ? stop() : play()),
      jump,
      refresh: (snap) => {
        measure();
        paint(place(), snap ? null : 0);
      },
      repeat: () => {
        repeated.current = latest.current.repeat ? around(place()) : null;
      },
    };
    // A place outside the part means nothing here: begin at its start.
    if (cursor.get() < start || cursor.get() > end) cursor.set(start);
    // Another lap or part: the zone to repeat is the one where the car is now.
    player.current.repeat();

    const observer = new ResizeObserver(() => player.current?.refresh(false));
    for (const element of [stage, ...boxes]) observer.observe(element);
    measure();
    // Pointing at a chart or the slider moves the cars there, also while they drive.
    const stopListening = cursor.on(() => {
      if (moving) return;
      const metre = place();
      if (repeated.current) repeated.current = around(metre);
      now = valueBetween(line.time, metre);
      paint(metre, null);
    });
    const onHidden = () => document.hidden && frame && stop();
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.ctrlKey || event.altKey || event.metaKey || event.shiftKey) return;
      const target = event.target instanceof Element ? event.target : document.body;
      if (target.closest("input, select, textarea, dialog, [contenteditable], [role=slider]")) return;
      if (event.key === " ") {
        // Space presses a button that has the focus.
        if (target.closest("button, a, summary, [role=button]")) return;
        event.preventDefault();
        if (!event.repeat) player.current?.toggle();
      } else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
        if (!latest.current.parts.length) return;
        event.preventDefault();
        jump(event.key === "ArrowRight" ? 1 : -1);
      }
    };
    document.addEventListener("visibilitychange", onHidden);
    window.addEventListener("keydown", onKey);
    return () => {
      stop();
      player.current = null;
      stopListening();
      observer.disconnect();
      document.removeEventListener("visibilitychange", onHidden);
      window.removeEventListener("keydown", onKey);
    };
  }, [you, other, road, usable, start, end, isPart, signs]);

  // The texts and buttons can change without a new lap. While it plays, the next picture does it.
  useLayoutEffect(() => {
    if (!playing) player.current?.refresh(false);
  }, [names.reference, names.lap, playing, marks.map((mark) => mark.metre * mark.side).join()]);
  useLayoutEffect(() => player.current?.repeat(), [repeat]);
  useLayoutEffect(() => player.current?.refresh(true), [follow]);

  if (!usable || !road || !small)
    return <p className="m">This can't be replayed, because the recording has no places or times for it.</p>;

  const startAt = directionAt(road, 0) + Math.PI / 2;
  const across = [Math.cos(startAt) * 11, Math.sin(startAt) * 11];
  const pedal = (name: "throttle" | "brake", colour: string) => (
    <div>
      <div className="s m">{name === "throttle" ? "Throttle" : "Brake"}</div>
      <svg width={218} height={other ? 16 : 10} aria-hidden="true">
        <rect data-part={name} width={218} height={10} fill={colour} />
        {other && <rect data-part={`their-${name}`} y={11} width={218} height={5} fill="var(--ref)" />}
      </svg>
    </div>
  );
  const panel = { background: "var(--pan)", padding: "12px 16px", left: 12, width: 250 };
  return (
    <div ref={host}>
      <div className="stage" data-part="stage">
        <svg
          role="img"
          aria-label={other ? `Replay of ${names.lap} against ${names.reference}` : `Replay of ${names.lap}`}
        >
          <g data-part="world" fill="none" strokeLinejoin="round" strokeLinecap="round">
            {isPart && (
              <g opacity={0.35}>
                <path data-part="road" d={roadPath(road, 0, road.x.length - 1)} stroke="var(--road)" />
              </g>
            )}
            <path data-part="edge" d={roadPath(road, start, end)} stroke="var(--ink)" opacity={0.35} />
            <path data-part="road" d={roadPath(road, start, end)} stroke="var(--road)" />
            <path
              data-part="start"
              d={`M${road.x[0] - across[0]} ${road.z[0] - across[1]}l${2 * across[0]} ${2 * across[1]}`}
              stroke="var(--ink)"
              strokeLinecap="butt"
            />
          </g>
          {other && (
            <path data-part="their-trail" fill="none" stroke="var(--ref)" strokeWidth={3} strokeDasharray="5 5" opacity={0.8} />
          )}
          <path data-part="trail" fill="none" stroke="var(--me)" strokeWidth={4} strokeLinecap="round" opacity={0.5} />
          <g data-part="marks">
            {marks.map(({ metre, side }) =>
              side > 0 ? (
                <rect key={metre} x={-2.5} width={5} fill="var(--me)" stroke="var(--bg)" />
              ) : (
                <rect key={-metre} x={-2.5} width={5} fill="var(--pan)" stroke="var(--ink)" strokeWidth={1.5} />
              ),
            )}
          </g>
          <g data-part="signs" textAnchor="middle" fontSize={15} fontWeight={600}>
            {signs.map((zone) => (
              <g key={zone.number}>
                <circle r={SIGN} fill="var(--bg)" stroke="var(--ink)" strokeWidth={2} />
                <text y={5}>{zone.number}</text>
              </g>
            ))}
          </g>
          {other && <path data-part="bracket" fill="none" stroke="var(--ink)" strokeWidth={2} />}
          <path data-part="car" d={CAR} fill="var(--me)" stroke="var(--bg)" strokeWidth={1.5} />
          {other && (
            <>
              <path data-part="their-car" d={OUTLINE} fill="none" stroke="var(--ink)" strokeWidth={2.5} strokeLinejoin="round" />
              <path
                data-part="arrow"
                d="M-14-14L14 0L-14 14Z"
                fill="var(--pan)"
                stroke="var(--ink)"
                strokeWidth={2.5}
                strokeLinejoin="round"
              />
            </>
          )}
        </svg>
        <div className="hud" style={{ ...panel, top: 12 }}>
          <div className="r" data-part="big" style={{ fontSize: 56, lineHeight: 1, fontWeight: 600 }} />
          {/* The key keeps React's own text apart from the one that the pictures write. */}
          <div className="m" data-part="words" key={other ? "both" : "alone"}>
            {other ? null : lap.lap_time_ms === null ? "of a lap that wasn't finished" : `of ${lapTime(lap.lap_time_ms)}`}
          </div>
        </div>
        <div className="hud" style={{ ...panel, bottom: 12 }}>
          <div className="row" style={{ alignItems: "end", justifyContent: "space-between", flexWrap: "nowrap" }}>
            <div style={{ whiteSpace: "nowrap" }}>
              <span className="r" data-part="speed" style={{ fontSize: 64, lineHeight: 1, fontWeight: 600 }} />
              <span className="m"> km/h</span>
            </div>
            <span className="r" data-part="gear" style={{ fontSize: 18, fontWeight: 600, whiteSpace: "nowrap" }} />
          </div>
          {other && (
            <div className="s" style={{ display: "flex", gap: 8, alignItems: "center", whiteSpace: "nowrap" }}>
              <svg width={14} height={16} viewBox="-14 -20 28 36" aria-hidden="true" style={{ flex: "none" }}>
                <path d={OUTLINE} fill="none" stroke="var(--ink)" strokeWidth={4} strokeLinejoin="round" />
              </svg>
              <span>
                <span data-part="their-speed" /> km/h
              </span>
              <span data-part="their-gear" style={{ marginLeft: "auto" }} />
            </div>
          )}
          {pedal("throttle", "var(--gain)")}
          {pedal("brake", "var(--loss)")}
        </div>
        <svg
          className="hud"
          data-part="small"
          aria-hidden="true"
          style={{ inset: "auto 12px 12px auto", ...SMALL, background: "var(--pan)" }}
        >
          <g transform={`translate(${small.left} ${small.top}) scale(${small.perMetre})`}>
            <path
              d={roadPath(road, 0, road.x.length - 1)}
              fill="none"
              stroke="var(--road)"
              strokeWidth={5 / small.perMetre}
              strokeLinejoin="round"
            />
          </g>
          <circle data-part="dot" r={6} fill="var(--me)" />
          {other && <circle data-part="their-dot" r={8} fill="none" stroke="var(--ink)" strokeWidth={2} />}
        </svg>
      </div>
      <input
        type="range"
        data-part="slider"
        min={start}
        max={end}
        step="any"
        aria-label="Position on the lap"
        onInput={(event) => cursor.set(+event.currentTarget.value)}
      />
      <div className="row" style={{ marginTop: 8 }}>
        <button type="button" className="go" style={{ minWidth: 92 }} onClick={() => player.current?.toggle()}>
          {playing ? "Pause" : "Play"}
        </button>
        {parts.length > 0 && (
          <>
            <button type="button" onClick={() => player.current?.jump(-1)}>
              Previous zone
            </button>
            <button type="button" onClick={() => player.current?.jump(1)}>
              Next zone
            </button>
          </>
        )}
        {(isPart || parts.length > 0) && (
          <button type="button" aria-pressed={repeat} onClick={() => setRepeat(!repeat)}>
            {isPart ? "Repeat this part" : "Repeat this zone"}
          </button>
        )}
        <button type="button" aria-pressed={follow} onClick={() => setFollow(!follow)}>
          Follow the car
        </button>
        <span style={{ width: 12 }} />
        <span className="row" role="group" aria-label="Speed of the replay">
          {SPEEDS.map((option) => (
            <button key={option} type="button" aria-pressed={option === speed} onClick={() => setSpeed(option)}>
              {option}×
            </button>
          ))}
        </span>
        <span className="keys">
          Space plays.{parts.length > 0 && " Left and right change zone."}
          {marks.length > 0 && " Bars across the road show where braking starts."}
          {other && ` Solid is ${names.lap}, outline is ${names.reference}.`}
        </span>
      </div>
    </div>
  );
}

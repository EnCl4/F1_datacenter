/** This lap, at the top of "Everything" (R3.1). All of it changes 20 times a second. */
import { useRef } from "react";
import { lapTime, MISSING, number, signed } from "../../format";
import type { LiveStore } from "../../live/stream";
import { isRace, known } from "../../live/types";
import { set, useLive, useWrite, write } from "./common";
import { bestLap } from "./Laps";
import { gapTitle, lapNote, momentTime, sectorsShown, stopOfLap } from "./words";

/** The line is drawn anew this often. */
const CURVE_EVERY_MS = 300;

/** "lo" when time is lost against the other, "ga" when gained. */
export const gapClass = (gap: number | null) =>
  gap === null || Math.abs(gap) < 0.05 ? "" : gap > 0 ? "lo" : "ga";

/** The gap now, null on a lap with a stop: it says nothing there. */
export const gapNow = (store: LiveStore): number | null => {
  const gap = store.data.fast?.gap;
  return known(gap) && !stopOfLap(store.data) ? gap : null;
};

/** The gap around this lap; `big` has the scale written beside it. */
export function Curve({ big = false, height }: { big?: boolean; height: number }) {
  const host = useRef<HTMLDivElement>(null);
  const last = useRef(-Infinity);
  useWrite((store) => {
    const box = host.current;
    const now = performance.now();
    if (!box || now - last.current < CURVE_EVERY_MS) return;
    last.current = now;
    const svg = box.firstElementChild as SVGSVGElement;
    const width = box.clientWidth;
    const length = store.data.drive?.length_m;
    const points = stopOfLap(store.data) ? [] : store.curve;
    svg.style.visibility = width && known(length) && points.length ? "visible" : "hidden";
    if (!width || !known(length) || !points.length) return;
    set(svg, "width", width);
    const most = Math.max(0.5, ...points.map((p) => Math.abs(p.gap)));
    const left = big ? 56 : 0;
    const x = (dist: number) => left + (dist / length) * (width - left - 8);
    const middle = height / 2 - (big ? 8 : 0);
    const y = (gap: number) => middle - (gap / most) * (height / 2 - (big ? 26 : 4));
    const [zero, line, dot, up, down, none, start, end] = Array.from(svg.children);
    set(zero, "x1", left);
    set(zero, "x2", width);
    set(zero, "y1", y(0));
    set(zero, "y2", y(0));
    set(line, "d", "M" + points.map((p) => `${x(p.dist).toFixed(1)} ${y(p.gap).toFixed(1)}`).join("L"));
    const tip = points.at(-1)!;
    set(dot, "cx", x(tip.dist));
    set(dot, "cy", y(tip.gap));
    if (big) {
      write(up, `${signed(most, 1)} s`);
      set(up, "y", y(most) + 5);
      write(down, `${signed(-most, 1)} s`);
      set(down, "y", y(-most) + 5);
      write(none, "±0");
      set(none, "y", y(0) + 5);
      set(start, "x", left);
      set(start, "y", height - 2);
      set(end, "x", width - 4);
      set(end, "y", height - 2);
    }
  });
  return (
    <div ref={host} className="curve" style={{ height }}>
      <svg height={height} role="img" aria-label="Gap to the reference lap around this lap">
        <line stroke="var(--line)" />
        <path fill="none" stroke="var(--ink)" strokeWidth={big ? 3 : 2} />
        <circle r={big ? 6 : 4} fill="var(--me)" />
        <text className="q" x="0" />
        <text className="q" x="0" />
        <text className="q" x="0" />
        <text className="q">{big ? "Start" : ""}</text>
        <text className="q" textAnchor="end">
          {big ? "Finish" : ""}
        </text>
      </svg>
    </div>
  );
}

export function Strip() {
  const root = useRef<HTMLElement>(null);
  const differs = useLive((s) => s.data.race?.reference?.differs?.join(" · ") ?? "");
  useWrite((store) => {
    const host = root.current;
    if (!host) return;
    const state = store.data;
    const { fast, drive } = state;
    const part = (name: string) => host.querySelector(`[data-v="${name}"]`)!;
    const put = (name: string, text: string) => write(part(name), text);
    const stop = stopOfLap(state);
    const best = bestLap(state.laps);
    put("pos", drive?.kind !== "trial" && known(fast?.pos) ? `P${fast.pos}` : MISSING);
    const total = isRace(state) && known(drive?.laps_total) ? ` / ${drive.laps_total}` : "";
    put("lap", known(fast?.lap) ? `${fast.lap}${total}` : MISSING);
    const counts = fast?.counts ?? null;
    const why = counts === false ? lapNote({ counts, why_not: fast?.why_not ?? null } as never, false) : "";
    put(
      "time-label",
      counts === null ? "This lap" : counts ? "This lap, counts" : `This lap doesn't count${why === "doesn't count" ? "" : `: ${why}`}`,
    );
    set(part("time-label"), "class", counts === false ? "lo" : "m");
    put("time", momentTime(fast?.lap_ms));
    put("expect", stop ? MISSING : momentTime(fast?.expect_ms));
    const gap = gapNow(store);
    put("gap-label", stop ? "Lap with a stop" : gapTitle(state, "all"));
    put("gap", signed(gap, 2));
    set(part("gap"), "class", `v b r ${gapClass(gap)}`);
    const theirs = best ? [best.s1, best.s2, best.s3] : [];
    sectorsShown(state).forEach((ms, i) => {
      put(`s${i + 1}`, known(ms) && ms > 0 ? number(ms / 1000, 1) : MISSING);
      const against = theirs[i];
      const diff = !stop && known(ms) && ms > 0 && known(against) ? (ms - against) / 1000 : null;
      put(`d${i + 1}`, diff === null ? "" : signed(diff, 2));
      set(part(`d${i + 1}`), "class", `r diff ${diff === null || Math.abs(diff) < 0.005 ? "" : diff > 0 ? "lo" : "ga"}`);
    });
    put("last", lapTime(state.laps?.at(-1)?.ms));
    put("best", lapTime(best?.ms));
  });

  const cell = (label: string, name: string, big = false) => (
    <div>
      <div className="m">{label}</div>
      <div data-v={name} className={big ? "v b r" : "v r"} />
    </div>
  );
  return (
    <section className="pan strip" ref={root}>
      {cell("Position", "pos", true)}
      {cell("Lap", "lap")}
      <div>
        <div data-v="time-label" className="m" />
        <div data-v="time" className="v r" />
      </div>
      {cell("Expected", "expect")}
      <div className="gapcell">
        <div>
          <div data-v="gap-label" className="m" />
          <div data-v="gap" className="v b r" />
        </div>
        <Curve height={58} />
      </div>
      <div className="sectors">
        {[1, 2, 3].map((n) => (
          <div key={n}>
            <div className="m">Sector {n}</div>
            <div data-v={`s${n}`} className="r sector" />
            <div data-v={`d${n}`} />
          </div>
        ))}
      </div>
      {cell("Last lap", "last")}
      {cell("Best lap", "best")}
      {differs ? <div className="differs m">The gap is against another lap. What differs: {differs}</div> : null}
    </section>
  );
}

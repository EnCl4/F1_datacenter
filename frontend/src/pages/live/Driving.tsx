/** "While driving": the few things that matter, very large, each in its own place (R2). */
import { useRef } from "react";
import { lapTime, MISSING, number, signed } from "../../format";
import { rejoin, withPenalties } from "../../live/forecast";
import { plannedSet, plannedTyre } from "../../live/plan";
import { isRace, known, safetyCarOut, tyreName } from "../../live/types";
import { set, TyreMark, useLive, useStore, useWrite, write } from "./common";
import { bestLap } from "./Laps";
import { wingNote } from "./Stop";
import { gapClass, gapNow } from "./Strip";
import { heat } from "./Tyres";
import { TopWarning } from "./Warn";
import { differsShort, drivingTrend, gapTitle, momentTime, nameOf, noRival, shortName, stopOfLap } from "./words";

/** After a stop, how it went stays for so many laps. */
const DONE_LAPS = 2;

function Top() {
  const pos = useRef<HTMLDivElement>(null);
  const lap = useRef<HTMLDivElement>(null);
  const penalties = useLive((s) => {
    const found = withPenalties(s.data);
    return found !== null && found !== s.data.fast?.pos ? found : null;
  });
  useWrite((store) => {
    const { fast, drive } = store.data;
    write(pos.current, drive?.kind !== "trial" && known(fast?.pos) ? `P${fast.pos}` : MISSING);
    const total = isRace(store.data) && known(drive?.laps_total) ? ` / ${drive.laps_total}` : "";
    write(lap.current, known(fast?.lap) ? `${fast.lap}${total}` : MISSING);
  });
  return (
    <section className="pan top">
      <div className="posbox">
        <div className="l small">{penalties === null ? "\u00a0" : `P${penalties} with penalties`}</div>
        <div className="x" ref={pos} data-v="pos" />
      </div>
      <div className="lapbox">
        <div className="l">Lap</div>
        <div className="x lapn" ref={lap} data-v="lap" />
      </div>
      <TopWarning />
    </section>
  );
}

function Rival({ side }: { side: -1 | 1 }) {
  const gap = useRef<HTMLDivElement>(null);
  const race = useLive((s) => s.data.race);
  useLive((s) => s.data.drive);
  const inPits = useLive((s) => {
    const rival = side < 0 ? s.data.race?.ahead : s.data.race?.behind;
    return !!rival && (s.data.fast?.cars[rival.car]?.[3] ?? 0) > 0;
  });
  const state = useStore().data;
  const rival = (side < 0 ? race?.ahead : race?.behind) ?? null;
  // The number moves with every message; who it is comes with the slower ones.
  useWrite((store) => {
    const now = rival ? store.data.fast?.cars[rival.car]?.[2] : null;
    const right = known(now) && now * side <= 0;
    write(gap.current, right ? number(Math.abs(now), 1) : MISSING);
  });
  return (
    <section className="pan rivalbox">
      <div className="row sp">
        <span className="l">{side < 0 ? "Ahead" : "Behind"}</span>
        <span className="l who">{rival ? shortName(nameOf(state, rival.car)) : "\u00a0"}</span>
      </div>
      <div className="x hu" ref={gap} data-v={side < 0 ? "ahead" : "behind"} />
      <div className="tr">{rival ? drivingTrend(rival.change, side, inPits) : noRival(state, side)}</div>
    </section>
  );
}

function Gap({ big = false }: { big?: boolean }) {
  const label = useRef<HTMLDivElement>(null);
  const gap = useRef<HTMLDivElement>(null);
  const expected = useRef<HTMLDivElement>(null);
  const differs = useLive((s) => differsShort(s.data.race?.reference?.differs ?? null));
  useWrite((store) => {
    const stop = stopOfLap(store.data);
    const value = gapNow(store);
    write(label.current, stop ? "Lap with a stop" : gapTitle(store.data, "drive"));
    write(gap.current, signed(value, 1));
    set(gap.current, "class", `x ${big ? "xx" : "hu"} ${gapClass(value)}`);
    const expect = stop ? null : store.data.fast?.expect_ms;
    write(expected.current, known(expect) ? `Expected ${momentTime(expect)}` : "\u00a0");
  });
  return (
    <section className={big ? "pan gapbox wide" : "pan gapbox"}>
      <div className="l" ref={label} />
      <div ref={gap} data-v="gap" />
      <div className="ex m" ref={expected} />
      <div className="differs m">{differs || "\u00a0"}</div>
    </section>
  );
}

function NextStop() {
  const store = useStore();
  useLive((s) => s.data.race);
  useLive((s) => s.data.car);
  useLive((s) => `${s.data.fast?.lap} ${s.data.fast?.pit}`);
  const plan = useLive((s) => s.plan);
  const stop = useLive((s) => s.stop);
  const state = store.data;
  const lap = state.fast?.lap;
  let label = "Next stop";
  let big = "No plan yet";
  let line = "\u00a0";
  if ((state.fast?.pit ?? 0) > 0) {
    label = "Your stop";
    big = "In the pits";
    line = stop?.forecast?.pos ? `forecast P${stop.forecast.pos}` : "place not forecast";
  } else if (plan && known(lap)) {
    const laps = plan.lap - lap;
    label = `Next stop, lap ${plan.lap}`;
    big = laps < 0 ? "Lap passed" : laps === 0 ? "This lap" : laps === 1 ? "Next lap" : `In ${laps} laps`;
    const chosen = plannedSet(state, plan);
    const tyre = (chosen ? tyreName(chosen.type) : plannedTyre(plan)) ?? "Tyre not chosen";
    const forecast = safetyCarOut(state) ? null : rejoin(state, plan.lap);
    const place = !forecast?.pos
      ? "place not known"
      : forecast.from === "game"
        ? `game says P${forecast.pos}`
        : `back in P${forecast.pos}`;
    line = laps < 0 ? `${tyre}, choose a new lap` : `${tyre}, ${place}`;
  } else if (stop && stop.phase !== "pits" && known(lap) && lap <= stop.lap + DONE_LAPS) {
    const forecast = stop.forecast?.pos ? `, forecast P${stop.forecast.pos}` : "";
    line = stop.pos === null ? "\u00a0" : `Stopped: P${stop.pos}${forecast}`;
  }
  return (
    <section className="pan stopbox">
      <div className="l">{label}</div>
      <div className="x stopbig" data-v="stop">{big}</div>
      <div className="tr">{line}</div>
      <div className="ex wing">{wingNote(state)}</div>
    </section>
  );
}

function LapBox({ which }: { which: "last" | "best" }) {
  const laps = useLive((s) => s.data.laps);
  const last = laps?.at(-1);
  const best = bestLap(laps);
  const ms = which === "last" ? last?.ms : best?.ms;
  return (
    <section className="pan">
      <div className="l">{which === "last" ? "Last lap" : "Best lap"}</div>
      <div className="x" data-v={which}>{lapTime(ms)}</div>
      {which === "last" ? (
        <div className="tr">
          {known(last?.ms) && known(best?.ms) ? `${signed((last.ms - best.ms) / 1000, 2)} s to your best` : "\u00a0"}
        </div>
      ) : null}
    </section>
  );
}

const CORNERS = ["Front left", "Front right", "Rear left", "Rear right"];

function DriveTyres() {
  const car = useLive((s) => s.data.car);
  const name = tyreName(car?.tyre);
  const age = known(car?.tyre_age) ? `${car.tyre_age} ${car.tyre_age === 1 ? "lap" : "laps"}` : null;
  return (
    <section className="pan tyrebox">
      <div className="row bigty">
        <span className="mark">
          <TyreMark type={car?.tyre} />
        </span>
        <span className="tr">{[name ?? "Tyre not known", age].filter(Boolean).join(", ")}</span>
      </div>
      <div className="dt">
        {CORNERS.map((corner, i) => {
          const wheel = car?.tyres[i];
          const hot = heat(wheel?.c);
          return (
            <div key={corner} className={hot ? "wt ex" : "wt"} role="group" aria-label={corner}>
              {known(wheel?.wear) ? <i style={{ height: `${Math.max(0, 100 - wheel.wear)}%` }} /> : null}
              <div>
                <div className="x wear">{known(wheel?.wear) ? `${number(wheel.wear)} %` : MISSING}</div>
                <div className="ex temp">
                  {known(wheel?.c) ? `${number(wheel.c)}°` : MISSING}
                  {hot ? ` ${hot}` : ""}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

function Box({ label, value, className }: { label: string; value: string; className?: string }) {
  return (
    <section className="pan">
      <div className="l">{label}</div>
      <div className={className ? `x ${className}` : "x"}>{value}</div>
    </section>
  );
}

function Bottom() {
  const car = useLive((s) => s.data.car);
  const cuts = useLive((s) => s.data.race?.cuts ?? null);
  useLive((s) => s.data.drive);
  const hot = useLive((s) => s.warnings.some((w) => w.id === "engine"));
  const racing = isRace(useStore().data);
  const fuel = racing ? car?.fuel_laps : null;
  const counted = racing && known(cuts) ? cuts % 3 : null;
  return (
    <div className="bottom">
      <Box label="Battery" value={known(car?.battery) ? `${number(car.battery)} %` : MISSING} />
      <Box label="Fuel to spare at the end, laps" value={signed(fuel, 1)} className={known(fuel) && fuel < 0 ? "lo" : undefined} />
      <Box label="Engine, °C" value={known(car?.engine_c) ? number(car.engine_c) : MISSING} className={hot ? "hot" : undefined} />
      <Box
        label={counted === 2 ? "Track limits: next is 3 s" : "Track-limit warnings"}
        value={counted === null ? MISSING : `${counted} of 3`}
      />
    </div>
  );
}

export function Driving() {
  const racing = useLive((s) => s.data.drive?.kind === "race");
  return (
    <div className={racing ? "live-drive race" : "live-drive other"}>
      <Top />
      <div className="pair">
        {racing ? (
          <>
            <Rival side={-1} />
            <Rival side={1} />
          </>
        ) : (
          <>
            <LapBox which="last" />
            <LapBox which="best" />
          </>
        )}
      </div>
      {racing ? (
        <div className="pair">
          <Gap />
          <NextStop />
        </div>
      ) : (
        <Gap big />
      )}
      <DriveTyres />
      <Bottom />
    </div>
  );
}

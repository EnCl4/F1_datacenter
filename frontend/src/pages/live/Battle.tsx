/** The car ahead and the car behind (R3.2). */
import { lapTime, MISSING, number, plural } from "../../format";
import { isRace, known, type Rival } from "../../live/types";
import { TyreMark, useLive, useStore } from "./common";
import { battleTrend, nameOf, noRival } from "./words";

/** The gap of the last minutes, as a small line. */
function Spark({ values }: { values: number[] }) {
  if (values.length < 2) return <svg width={110} height={44} />;
  const low = Math.min(...values);
  const range = Math.max(...values) - low || 1;
  const x = (i: number) => (i / (values.length - 1)) * 104 + 2;
  const y = (v: number) => 41 - ((v - low) / range) * 38;
  return (
    <svg width={110} height={44} aria-hidden="true">
      <path
        d={"M" + values.map((v, i) => `${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join("L")}
        fill="none"
        stroke="var(--ink)"
        strokeWidth="2"
      />
      <circle cx={x(values.length - 1)} cy={y(values.at(-1)!)} r="3.5" fill="var(--me)" />
    </svg>
  );
}

function One({ side, rival }: { side: -1 | 1; rival: Rival | null }) {
  const store = useStore();
  const state = store.data;
  const label = side < 0 ? "Ahead" : "Behind";
  const there = rival && state.race?.cars[rival.car];
  if (!rival || !there) {
    return (
      <div className="rival none m">
        {label}: {noRival(state, side)}
      </div>
    );
  }
  const inPits = (state.fast?.cars[rival.car]?.[3] ?? 0) > 0;
  const closing = side > 0 && known(rival.change) && rival.change <= -0.15;
  const stops = known(there.stops) ? plural(there.stops, "stop") : "stops not known";
  const age = known(there.age) ? `${plural(there.age, "lap")} old` : "age not known";
  return (
    <div className="rival">
      <div>
        <div className="m">{label}</div>
        <div className="v r">{known(rival.gap) ? `${number(rival.gap, 1)} s` : MISSING}</div>
      </div>
      <div className="who">
        <div className="r name" title={nameOf(state, rival.car)}>
          {nameOf(state, rival.car)}
        </div>
        <div className="m">
          <TyreMark type={there.tyre} /> {age}, {stops}
        </div>
        <div className="m">Last lap {lapTime(there.last_ms)}</div>
        <div className={closing && !inPits ? "lo" : "m"}>{battleTrend(rival.change, inPits)}</div>
      </div>
      <Spark values={(rival.line ?? []).filter(known).map(Math.abs)} />
    </div>
  );
}

export function Battle() {
  const race = useLive((s) => s.data.race);
  const drive = useLive((s) => s.data.drive);
  const state = useStore().data;
  return (
    <section className="pan">
      <h2>Battle</h2>
      {isRace(state) ? (
        <>
          <One side={-1} rival={race?.ahead ?? null} />
          <One side={1} rival={race?.behind ?? null} />
        </>
      ) : (
        <p className="m">
          {drive?.kind === "trial" ? "No rivals in a time trial." : "No gaps outside a race."}
        </p>
      )}
    </section>
  );
}

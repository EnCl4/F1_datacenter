/** The plan for the next stop and what follows from it (R4.1 to R4.14). */
import { useState, type KeyboardEvent, type PointerEvent as ReactPointerEvent } from "react";
import { useWidth } from "../../draw/base";
import { MISSING, number } from "../../format";
import {
  aroundLaps, lastsUntil, rejoin, stopLoss, tyreRule, tyreRuleText, wearOn, type Rejoin,
  type StopComparison,
} from "../../live/forecast";
import { plannedSet, plannedTyre, sortedSets, type Plan } from "../../live/plan";
import { isRace, isRainTyre, known, safetyCarOut, tyreName, type LiveState } from "../../live/types";
import { TyreMark, useLive, useStore } from "./common";
import { setNote, setTitle, stints } from "./words";
import { WET } from "./Weather";

/** A new front wing takes this much longer; it isn't part of the forecast. */
const WING = "With a new front wing, about 8\u00a0s more";

export const wingDamaged = (state: LiveState): boolean => {
  const damage = state.car?.damage;
  return (damage?.front_left_wing ?? 0) > 0 || (damage?.front_right_wing ?? 0) > 0;
};

export const wingNote = (state: LiveState) => (wingDamaged(state) ? WING : "\u00a0");

const KINDS = [19, 16, 20, 17, 21, 18, 22, 7, 8, 15];
const colour = (type: number | null) =>
  type === null || !KINDS.includes(type)
    ? "var(--road)"
    : `var(--tyre-${type === 19 || type === 16 || type === 20 ? "s" : type === 17 || type === 21 ? "m" : type === 18 || type === 22 ? "h" : type === 7 ? "i" : "w"})`;

const BAR_H = 86;
const FLAG_W = 62;

/** The race as a bar: the tyres so far, the planned stop as a flag, and the new set. */
function RaceBar({ plan }: { plan: Plan | null }) {
  const store = useStore();
  const state = store.data;
  const [host, width] = useWidth();
  const total = state.drive?.laps_total;
  const lap = state.fast?.lap;
  const length = state.drive?.length_m;
  const dist = state.fast?.dist;
  if (!known(total) || !known(lap) || total < 1) {
    return <div ref={host} style={{ height: BAR_H }} className="m">The length of the race isn't known.</div>;
  }
  const w = width || 800;
  const x = (l: number) => 6 + ((l - 1) / total) * (w - 12);
  const y = 30;
  const planned = plan && plan.lap >= lap ? plan : null;
  const set = plannedSet(state, plan);
  const past = stints(state.laps, lap, state.car?.tyre ?? null);
  const current = past.pop()!;
  const bar = (from: number, to: number, type: number | null, opacity: number, key: string) => (
    <rect
      key={key}
      x={x(from)}
      y={y}
      width={Math.max(0, x(to) - x(from) - 2)}
      height={16}
      rx={2}
      fill={colour(type)}
      opacity={opacity}
      stroke="var(--mut)"
      strokeWidth={1}
    />
  );
  const newType = plan?.set ? Number(plan.set.split("|")[0]) : null;
  const end = planned && set && known(set.laps) ? planned.lap + 1 + set.laps : null;
  const window = state.race?.window;
  const now = x(lap + (known(dist) && known(length) && length > 0 ? Math.max(0, dist / length) : 0));
  const flag = plan ? x(plan.lap + 1) : 0;
  const flip = flag + FLAG_W > w;

  const choose = (to: number) => store.choose({ lap: to });
  const onKeyDown = (event: KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[event.key];
    if (step) choose(plan!.lap + step);
    else if (event.key === "Home") choose(lap);
    else if (event.key === "End") choose(total);
    else return;
    event.preventDefault();
  };
  const onPointerDown = (event: ReactPointerEvent<SVGGElement>) => {
    event.preventDefault();
    event.currentTarget.focus();
    const box = event.currentTarget.ownerSVGElement!.getBoundingClientRect();
    const move = (e: PointerEvent) => choose(Math.round(((e.clientX - box.left - 6) / (w - 12)) * total));
    const up = () => {
      removeEventListener("pointermove", move);
      removeEventListener("pointerup", up);
      removeEventListener("pointercancel", up);
    };
    addEventListener("pointermove", move);
    addEventListener("pointerup", up);
    addEventListener("pointercancel", up);
  };

  return (
    <div ref={host} style={{ height: BAR_H }}>
      <svg width={w} height={BAR_H} role="group" aria-label={`Race of ${total} laps with your tyres and the planned stop`}>
        {past.map((s) => bar(s.from, s.to, s.tyre, 0.45, `past ${s.from}`))}
        {bar(current.from, Math.min(total + 1, (planned?.lap ?? lap) + 1), current.tyre, 1, "now")}
        {planned && end !== null ? bar(planned.lap + 1, Math.min(total + 1, end), newType, 0.75, "new") : null}
        {planned && end !== null && end < total + 1 ? (
          <>
            <rect x={x(end)} y={y} width={Math.max(0, x(total + 1) - x(end) - 2)} height={16} fill="none" stroke="var(--mut)" strokeDasharray="3 3" />
            <text className="q small" x={x(end) + 6} y={y + 13}>{total + 1 - end} laps short</text>
          </>
        ) : null}
        {Array.from({ length: Math.floor(total / 10) }, (_, i) => (i + 1) * 10).map((l) => (
          <text key={l} className="q" x={x(l + 0.5)} y={BAR_H - 4} textAnchor="middle">{l}</text>
        ))}
        {window && known(window[0]) && known(window[1]) && window[1] >= lap ? (
          <>
            <path d={`M${x(window[0])} ${y + 20}v4H${x(window[1] + 1)}v-4`} fill="none" stroke="var(--mut)" strokeWidth="1.5" />
            <text className="q small" x={Math.min(x(window[1] + 1) + 6, w - 150)} y={y + 36}>window the game suggests</text>
          </>
        ) : null}
        <path d={`M${now} ${y - 4}v24`} stroke="var(--me)" strokeWidth="3" />
        <text className="now" x={now} y={y - 9} textAnchor={planned && planned.lap - lap < 8 ? "end" : now < 30 ? "start" : "middle"}>now</text>
        {plan ? (
          <g
            className="flag"
            tabIndex={0}
            role="slider"
            aria-label="Lap of the next stop"
            aria-valuemin={lap}
            aria-valuemax={total}
            aria-valuenow={plan.lap}
            aria-valuetext={`lap ${plan.lap}`}
            onKeyDown={onKeyDown}
            onPointerDown={onPointerDown}
          >
            <rect x={flip ? flag - FLAG_W - 4 : flag - 22} y={0} width={FLAG_W + 26} height={54} fill="transparent" />
            <path d={`M${flag} 6v${y + 14}`} stroke="var(--ink)" strokeWidth="3" />
            <rect x={flip ? flag - FLAG_W : flag} y={4} width={FLAG_W} height={18} fill="var(--ink)" />
            <text className="onflag" x={(flip ? flag - FLAG_W : flag) + 6} y={18}>Lap {plan.lap}</text>
          </g>
        ) : null}
      </svg>
    </div>
  );
}

/** The sets that can still be fitted; rain tyres only when they could be wanted. */
function Chips({ plan }: { plan: Plan | null }) {
  const store = useStore();
  const state = store.data;
  const [rain, setRain] = useState(false);
  const sets = sortedSets(state);
  const race = state.race;
  const wet =
    (race?.weather ?? 0) >= WET ||
    !!race?.forecast?.some((f) => f.min <= 30 && (f.weather ?? 0) >= WET) ||
    isRainTyre(Number(plan?.set?.split("|")[0]));
  const shown = sets.filter((s) => rain || wet || !isRainTyre(s.type));
  return (
    <div className="chips" role="group" aria-label="Tyre for the next stop">
      {shown.map((s) => (
        <button
          key={s.key}
          type="button"
          className="chip"
          aria-pressed={plan?.set === s.key}
          onClick={() => store.choose({ set: s.key })}
        >
          <TyreMark type={s.type} />
          <span>
            {setTitle(s)}
            <small>{setNote(s)}</small>
          </span>
        </button>
      ))}
      {!sets.length ? <span className="m">The game gives no tyre sets yet.</span> : null}
      {!wet && sets.some((s) => isRainTyre(s.type)) ? (
        <button type="button" className="chip m" aria-expanded={rain} onClick={() => setRain(!rain)}>
          {rain ? "Hide rain tyres" : "Rain tyres"}
        </button>
      ) : null}
    </div>
  );
}

/** What the stop cost against what was forecast (R4.12). */
function Done({ stop, state }: { stop: StopComparison; state: LiveState }) {
  const forecast = stop.forecast;
  const lap = state.fast?.lap;
  return (
    <p className="done">
      <b>Stop done on lap {stop.lap}. </b>
      {stop.pos === null
        ? "Your place is compared 10 s after the pits. "
        : `Back in P${stop.pos}${forecast?.pos ? `, forecast P${forecast.pos}` : ""}. `}
      {stop.cost_s !== null
        ? `It cost ${number(stop.cost_s, 1)} s${known(forecast?.loss_s) ? `, forecast ${number(forecast.loss_s, 1)} s` : ""}.`
        : known(lap) && lap > stop.lap + 1
          ? "The time it cost isn't known."
          : "The time it cost is known at the end of this lap."}
    </p>
  );
}

function Figure({ label, value, note, bad }: { label: string; value: string; note: string; bad?: boolean }) {
  return (
    <div>
      <div className="m">{label}</div>
      <div className={bad ? "v r lo" : "v r"}>{value}</div>
      <div className="m">{note}</div>
    </div>
  );
}

function Figures({ plan }: { plan: Plan }) {
  const state = useStore().data;
  const safety = safetyCarOut(state);
  const forecast: Rejoin | null = rejoin(state, plan.lap);
  const loss = stopLoss(state);
  const wear = wearOn(state, plan.lap);
  const set = plannedSet(state, plan);
  const total = state.drive?.laps_total ?? null;
  const lasts = lastsUntil(set, plan.lap, total);
  const penalty = state.race?.penalty_s;
  const tyre = set ? tyreName(set.type) : plannedTyre(plan);
  const place = safety
    ? "not known with a safety car"
    : forecast?.from === "game"
      ? "the game's place; stop time not known"
      : forecast?.pos
        ? "forecast, if the others stay out"
        : "not known";
  return (
    <div className="figs">
      <Figure
        label="You come back in"
        value={forecast?.pos ? `P${forecast.pos}` : MISSING}
        note={penalty ? `${place}; +${number(penalty)} s penalty at the end` : place}
      />
      <Figure
        label="The stop costs"
        value={loss ? `${number(loss.s, 1)} s` : MISSING}
        note={
          safety ? "not measured with a safety car" : loss ? (loss.from ? `from ${loss.from}` : "source not known") : "not known"
        }
      />
      <Figure
        label="Your tyres by then"
        value={wear ? `${number(wear.wear)} %` : MISSING}
        note={wear ? `worst wheel, ${number(wear.per_lap, 1)} % a lap` : "not known"}
        bad={!!wear && wear.wear > 70}
      />
      <Figure
        label={`${tyre ?? "The new set"} lasts until`}
        value={!lasts ? MISSING : total !== null && lasts.until >= total ? "the end" : `lap ${lasts.until}`}
        note={
          !lasts
            ? set || !plan.set
              ? "not known"
              : "this set isn't in the game's list"
            : lasts.spare === null
              ? "length of the race not known"
              : lasts.spare >= 0
                ? `${lasts.spare} laps to spare`
                : "then one more stop"
        }
      />
    </div>
  );
}

export function Stop() {
  const store = useStore();
  useLive((s) => s.data.race);
  useLive((s) => s.data.car);
  useLive((s) => s.data.laps);
  useLive((s) => s.data.drive);
  useLive((s) => `${s.data.fast?.lap} ${s.data.fast?.pit}`);
  const plan = useLive((s) => s.plan);
  const stop = useLive((s) => s.stop);
  const stored = useLive((s) => s.book.stored);
  const state = store.data;
  if (!isRace(state)) return null;

  const lap = state.fast?.lap;
  const pit = (state.fast?.pit ?? 0) > 0;
  const safety = safetyCarOut(state);
  const set = plannedSet(state, plan);
  const rule = safety
    ? "Safety car: your place and the time a stop costs aren't known."
    : plan && known(lap) && plan.lap < lap && !pit
      ? `Lap ${plan.lap} has passed: choose a new one.`
      : set && tyreRule(state, set)
        ? `! ${tyreRuleText(set)}`
        : "";

  return (
    <section className="pan stop">
      <div className="row sp">
        <h2>Next stop</h2>
        <span className="m">Choose it in the game too: this page can't.</span>
      </div>
      <RaceBar plan={plan} />
      <Chips plan={plan} />
      <div className="stopline">
        <span className="r">{rule}</span>
        <span>{wingDamaged(state) ? WING : ""}</span>
      </div>
      {pit ? (
        <div className="inpits">
          <p>
            <b>In the pits{stop?.forecast?.pos ? `, forecast P${stop.forecast.pos}` : ""}. </b>
            The plan stands still until you are back out.
          </p>
        </div>
      ) : (
        <>
          <div className="cells" role="group" aria-label="Forecast for the laps around it">
            {aroundLaps(state, plan?.lap ?? null).map(({ lap: l, forecast }) => {
              const own = forecast?.from === "forecast" ? forecast : null;
              return (
                <button key={l} type="button" aria-pressed={l === plan?.lap} onClick={() => store.choose({ lap: l })}>
                  <small>Lap {l}</small>
                  <b>{own?.pos ? `P${own.pos}` : MISSING}</b>
                  <small>
                    {!own
                      ? "not known"
                      : own.traffic
                        ? "traffic"
                        : own.clear_s !== null
                          ? `${number(own.clear_s)} s clear`
                          : MISSING}
                  </small>
                </button>
              );
            })}
          </div>
          {plan ? (
            <Figures plan={plan} />
          ) : (
            <div className="noplan">
              {stop && stop.phase !== "pits" ? <Done stop={stop} state={state} /> : null}
              <p>Choose a lap or a tyre to plan the next stop. The boxes show where you would come back.</p>
            </div>
          )}
        </>
      )}
      {!stored ? <div className="lo">The browser refused to keep the plan: a reload loses it.</div> : null}
    </section>
  );
}

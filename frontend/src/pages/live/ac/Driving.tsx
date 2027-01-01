/**
 * "While driving": lap and place small, one warning, the difference and the expected lap very
 * large, and the fuel (R3.12). The grid is fixed: a missing value is "–" in the same place.
 *
 * The coach's corner has the row at the bottom. The gaps to the other cars (step C) get a row
 * of `.ac-drive` of their own above it; until then the difference and the fuel have that space.
 */
import { useRef } from "react";
import { MISSING, number } from "../../../format";
import { known } from "../../../live/types";
import { useLive, useWrite, write } from "../common";
import { TopWarning } from "../Warn";
import { differsShort } from "../words";
import { Flash } from "./Coach";
import { Difference, Expected } from "./common";
import { differenceLabel, differenceNote, fuelNote, lapOfRace } from "./words";

function Top() {
  const drive = useLive((s) => s.ac.drive);
  const finished = useLive((s) => s.ac.race?.finished === true);
  const place = useLive((s) => s.ac.race?.place ?? null);
  const lap = useRef<HTMLDivElement>(null);
  useWrite((store) => {
    const words = `Lap ${lapOfRace(store.ac.drive, store.ac.fast?.lap ?? null)}`;
    write(lap.current, store.ac.race?.finished ? "Finished" : words);
  });
  const racing = drive?.kind === "race";
  return (
    <section className="pan top">
      <div className="posbox">
        <div className="x" data-v="pos">{known(place) ? `P${place}` : `P${MISSING}`}</div>
        <div className="l">
          {racing ? (finished ? "at the finish" : "at the line") : drive?.kind ? "races only" : "\u00a0"}
        </div>
      </div>
      <div className="lapbox">
        <div className="x" ref={lap} data-v="lap" />
        <div className="l">{"\u00a0"}</div>
      </div>
      <TopWarning />
    </section>
  );
}

function Gap() {
  const label = useLive((s) => differenceLabel(s.ac.race));
  const note = useLive((s) => differenceNote(s.ac.fast, s.ac.race));
  const differs = useLive((s) => differsShort(s.ac.race?.reference?.differs ?? null));
  return (
    <section className="pan gap">
      <div className="l">{label}</div>
      <Difference className="x huge" />
      <Expected className="say" before="Expected " />
      <div className="foot">{note ? <div className="say">{note}</div> : <div className="l">{differs}</div>}</div>
    </section>
  );
}

function Fuel() {
  const laps = useLive((s) => s.ac.car?.fuel_laps ?? null);
  const note = useLive((s) => fuelNote(s.ac.car, s.ac.race));
  const finished = useLive((s) => s.ac.race?.finished === true);
  return (
    <section className="pan fuel">
      <div className="l">Fuel, laps</div>
      <div className="x large" data-v="fuel">{number(finished ? null : laps, 1)}</div>
      <div className="foot say">{note}</div>
    </section>
  );
}

export function Driving() {
  return (
    <div className="ac-drive">
      <Top />
      <div className="ac-main">
        <Gap />
        <Fuel />
      </div>
      <Flash />
    </div>
  );
}

/**
 * "Everything", in the three rows of design 5.5. The coach has the left panel of the second row
 * and the pace at the bottom left; the sectors of this lap are in the list of laps. What the
 * other cars (step C) will add takes the panel at the bottom right.
 */
import { MISSING, number } from "../../../format";
import { known } from "../../../live/types";
import { useLive } from "../common";
import { Warnings } from "../Warn";
import { Work } from "./Coach";
import { Circuit } from "./Map";
import { Others } from "./Side";
import { Laps } from "./Laps";
import { Pace } from "./Pace";
import { Tyres } from "./Tyres";
import { Difference, Expected } from "./common";
import {
  bestLine,
  countsWords,
  differenceLabel,
  differenceNote,
  fuelNote,
  lapOfRace,
  placeNote,
} from "./words";

function Figures() {
  const label = useLive((s) => differenceLabel(s.ac.race));
  const note = useLive((s) => differenceNote(s.ac.fast, s.ac.race));
  const best = useLive((s) => bestLine(s.ac.race));
  const finished = useLive((s) => s.ac.race?.finished === true);
  const lap = useLive((s) => lapOfRace(s.ac.drive, s.ac.fast?.lap ?? null));
  const counts = useLive((s) => countsWords(s.ac.fast));
  const place = useLive((s) => s.ac.race?.place ?? null);
  const placed = useLive((s) => placeNote(s.ac.drive, s.ac.race));
  const fuel = useLive((s) => s.ac.car?.fuel_laps ?? null);
  const fuelled = useLive((s) => fuelNote(s.ac.car, s.ac.race));
  return (
    <div className="ac-figures">
      <section className="pan">
        <div className="l">{label}</div>
        <Difference />
        <div className="sub">{note}</div>
      </section>
      <section className="pan">
        <div className="l">Expected lap</div>
        <Expected className="x" />
        <div className="sub">{best}</div>
      </section>
      <section className="pan">
        <div className="l">{finished ? "Race" : "Lap"}</div>
        <div className="x" data-v="lap">{finished ? "Finished" : lap}</div>
        <div className="sub">
          {finished ? (known(place) ? `In place ${place}` : "") : counts}
        </div>
      </section>
      <section className="pan">
        <div className="l">Place</div>
        <div className="x" data-v="pos">{known(place) ? place : MISSING}</div>
        <div className="sub">{placed}</div>
      </section>
      <section className="pan">
        <div className="l">Fuel, laps</div>
        <div className="x" data-v="fuel">{number(finished ? null : fuel, 1)}</div>
        <div className="sub">{fuelled}</div>
      </section>
    </div>
  );
}

export function Everything() {
  return (
    <div className="ac-all">
      <Warnings />
      <Figures />
      <div className="ac-row">
        <Work />
        <Circuit />
        <Tyres />
      </div>
      <div className="ac-row">
        <Pace />
        <Laps />
        <Others />
      </div>
    </div>
  );
}

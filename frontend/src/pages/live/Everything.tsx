/** "Everything": all of it, as a race engineer looks at it (R3). */
import { Battle } from "./Battle";
import { Cars } from "./Cars";
import { useLive } from "./common";
import { Energy } from "./Energy";
import { Happened } from "./Happened";
import { Health } from "./Health";
import { Laps } from "./Laps";
import { Circuit } from "./Map";
import { Ring } from "./Ring";
import { Stop } from "./Stop";
import { Curve, Strip } from "./Strip";
import { Tyres } from "./Tyres";
import { Warnings } from "./Warn";
import { Weather } from "./Weather";

export function Everything() {
  const kind = useLive((s) => s.data.drive?.kind ?? null);
  const racing = kind === "race";
  // Where more than one car is out, they are listed; else the driver's laps take that place.
  const field = racing || kind === "practice" || kind === "qualifying";
  return (
    <>
      <Strip />
      <Warnings />
      <div className="cols">
        <div className="col">
          <Battle />
          {field ? <Cars /> : <Laps />}
        </div>
        <div className="col">
          {racing ? (
            <Stop />
          ) : (
            <section className="pan">
              <h2>Gap to best lap, around the circuit</h2>
              <Curve big height={300} />
              <p className="m">
                {kind === "trial"
                  ? "No stops in a time trial, so your lap has the space of the plan."
                  : "No plan outside a race, so your lap has its space."}
              </p>
            </section>
          )}
          <div className={racing ? "maprow race" : "maprow"}>
            <Circuit height={racing ? 296 : 230} />
            {racing ? <Ring /> : null}
            <Happened />
          </div>
        </div>
        <div className="col">
          <Tyres />
          <Energy />
          <Health />
          <Weather />
        </div>
      </div>
      {field ? <Laps /> : null}
    </>
  );
}

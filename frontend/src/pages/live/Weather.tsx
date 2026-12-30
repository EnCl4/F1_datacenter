/** Weather now, and the game's forecast with its chance of rain (R3.8, D9). */
import { MISSING, number } from "../../format";
import { isRace, known } from "../../live/types";
import { useLive, useStore } from "./common";

const WEATHER = ["Clear", "Light cloud", "Overcast", "Light rain", "Heavy rain", "Storm"];
/** From this number on it rains. */
export const WET = 3;

export function Weather() {
  const race = useLive((s) => s.data.race);
  const drive = useLive((s) => s.data.drive);
  const state = useStore().data;
  const forecast = race?.forecast ?? [];
  const now = [
    known(race?.weather) ? (WEATHER[race.weather] ?? MISSING) : MISSING,
    `air ${known(race?.air_c) ? `${number(race.air_c)} °C` : MISSING}`,
    `track ${known(race?.track_c) ? `${number(race.track_c)} °C` : MISSING}`,
  ];
  return (
    <section className="pan">
      <div className="row sp">
        <h2>Weather</h2>
        <span className="m">{now.join(", ")}</span>
      </div>
      {drive?.kind === "trial" && !isRace(state) ? (
        <p className="m">It stays the same in a time trial.</p>
      ) : forecast.length ? (
        <>
          <div className="forecast">
            {forecast.map((f) => {
              const wet = known(f.weather) && f.weather >= WET;
              const chance = known(f.rain_pct) ? f.rain_pct : null;
              return (
                <div key={f.min}>
                  <div className="rainbar">
                    <span className="r">{chance === null ? MISSING : `${number(chance)} %`}</span>
                    <div
                      className={wet ? "wet" : undefined}
                      style={{ height: Math.max(2, (chance ?? 0) * 0.36) }}
                    />
                  </div>
                  <div className="m at">{f.min || "now"}</div>
                  <div className="at">{wet ? "rain" : "\u00a0"}</div>
                </div>
              );
            })}
          </div>
          <p className="m small">
            Chance of rain, in minutes from now
            {forecast.some((f) => (f.weather ?? 0) >= WET) ? '. "rain": the weather the game forecasts' : ""}
          </p>
        </>
      ) : (
        <p className="m">No forecast.</p>
      )}
    </section>
  );
}

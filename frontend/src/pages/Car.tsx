/**
 * Car (R8): the tyres and brakes, fuel and battery, the setup and every value of a drive.
 * The lap, the view and the value of the tyres are in the address:
 * `#/car/<uid>/<lap>?view=tyres&show=core`. Assetto Corsa gives no setup.
 */
import { useState } from "react";
import { ask, useAnswer, type Wheel } from "../api";
import type { PageProps } from "../App";
import { isAssettoCorsa } from "../format";
import { Head } from "../parts/Head";
import { Shown } from "../parts/Shown";
import { Toggles } from "../parts/Toggles";
import { AllValues } from "./car/AllValues";
import { carLaps } from "./car/common";
import { Fuel } from "./car/Fuel";
import { Setup } from "./car/Setup";
import { Tyres } from "./car/Tyres";
import { isMetric, metricsOf } from "./car/values";

type View = "tyres" | "fuel" | "setup" | "all";

export function Car({ drive, drives, address, go, setParams }: PageProps) {
  const uid = drive.session_uid;
  const car = useAnswer(ask.car(uid));
  const laps = useAnswer(ask.laps(uid));
  const [tyre, setTyre] = useState<Wheel>("fl");

  const assettoCorsa = isAssettoCorsa(drive.game);
  const { view: asked, show } = address.params;
  const view: View =
    asked === "fuel" || (asked === "setup" && !assettoCorsa) || asked === "all" ? asked : "tyres";
  const battery = car.data?.laps.some((r) => r.ers_start_mj !== null) ?? true;
  const views = (
    <Toggles<View>
      label="What to see"
      options={[
        ["tyres", "Tyres and brakes"],
        ["fuel", battery ? "Fuel and battery" : "Fuel"],
        ...(assettoCorsa ? [] : [["setup", "Setup"] as const]),
        ["all", "All values"],
      ]}
      value={view}
      onChange={(next) => setParams({ view: next })}
    />
  );

  // The setup doesn't need the car data: it stays when that is missing.
  if (view === "setup") {
    return (
      <Setup drive={drive} drives={drives}>
        {views}
      </Setup>
    );
  }
  if (!car.data || !laps.data) {
    return (
      <>
        <Head title="Car">{views}</Head>
        {car.data ? <Shown answer={laps}>{() => null}</Shown> : <Shown answer={car}>{() => null}</Shown>}
      </>
    );
  }
  if (!car.data.laps.length) {
    return <Head title="No car data was recorded for this drive.">{views}</Head>;
  }

  const data = carLaps(car.data.laps, laps.data.items, drive.best_lap_number, address.lap, (lap) =>
    go({ lap }),
  );
  if (view === "all") {
    return (
      <AllValues rows={data.rows} lapOf={data.lapOf} assettoCorsa={assettoCorsa}>
        {views}
      </AllValues>
    );
  }
  if (view === "fuel") {
    return (
      <Fuel data={data} game={drive.game}>
        {views}
      </Fuel>
    );
  }
  return (
    <Tyres
      uid={uid}
      data={data}
      assettoCorsa={assettoCorsa}
      metric={isMetric(show) && metricsOf(assettoCorsa).includes(show) ? show : "core"}
      onMetric={(metric) => setParams({ show: metric })}
      tyre={tyre}
      onTyre={setTyre}
    >
      {views}
    </Tyres>
  );
}

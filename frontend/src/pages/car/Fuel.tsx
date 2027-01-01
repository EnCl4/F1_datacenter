/** "Fuel and battery": what each lap used, above its lap time (R8.5). */
import type { ReactNode } from "react";
import type { LapCarRow } from "../../api";
import { LapChart } from "../../draw/LapChart";
import * as format from "../../format";
import { Head } from "../../parts/Head";
import { LapBar, LapTimes, type CarLaps } from "./common";
import { constant, extremes } from "./values";

/** `game` says the unit of the fuel: the columns are named after kilograms for both. */
export function Fuel({ data, game, children }: { data: CarLaps; game?: string; children: ReactNode }) {
  const { shown, numbers, lap, rows, choose } = data;
  const car = rows.find((r) => r.lap_number === lap);
  const column = (name: keyof LapCarRow) => shown.map((r) => r[name] as number | null);
  const one = (v: number) => format.number(v, 1);
  const two = (v: number) => format.number(v, 2);
  const unit = format.fuelUnit(game);

  const used = column("fuel_used_kg");
  const spent = extremes(used.filter((v) => v !== null && v > 0));
  const load = constant([...column("fuel_start_kg"), ...column("fuel_end_kg")]);
  const fuelFixed = constant(used);

  const charge = column("ers_end_mj");
  const hasBattery = rows.some((r) => r.ers_start_mj !== null || r.ers_end_mj !== null);
  const level = constant([...column("ers_start_mj"), ...charge]);
  const ends = extremes(charge);

  const title =
    !spent && used.some((v) => v !== null)
      ? "This drive used no fuel."
      : car?.fuel_used_kg == null
        ? `The fuel used on lap ${lap} isn't known.`
        : `You used ${format.fuel(car.fuel_used_kg, game, 2)} of fuel on lap ${lap}.`;
  const detail = [
    load !== null
      ? `The game kept the fuel at ${format.fuel(load, game)} in this drive.`
      : spent && numbers.length > 1
        ? `Laps of this drive used between ${two(spent[0])} and ${two(spent[1])} ${unit}.`
        : "",
    level !== null
      ? `The game kept the battery at ${one(level)} MJ in this drive.`
      : hasBattery && ends && numbers.length > 1
        ? `The battery ends a lap with ${one(ends[0])} to ${one(ends[1])} MJ.`
        : "",
  ]
    .filter(Boolean)
    .join(" ");

  const net = car?.ers_balance_mj;
  const battery =
    car?.ers_end_mj == null
      ? format.MISSING
      : `${one(car.ers_end_mj)} MJ` +
        (net == null ? "" : `, ${net < 0 ? "used" : "gained"} ${one(Math.abs(net))} MJ net`);

  return (
    <>
      <Head title={title} sub={detail || null}>
        {children}
      </Head>
      <LapBar data={data} />
      {!used.some((v) => v !== null) ? (
        <p className="m">The fuel used wasn't recorded.</p>
      ) : (
        fuelFixed === null &&
        spent && (
          <LapChart
            title="Fuel used"
            value={format.fuel(car?.fuel_used_kg, game, 2)}
            laps={numbers}
            lines={[{ name: `Fuel used, ${unit}`, values: used, colour: "var(--road)" }]}
            kind="bars"
            height={150}
            format={two}
            lap={lap}
            onLap={choose}
          />
        )
      )}
      {level === null && ends && (
        <div className="car-next">
          <LapChart
            title="Battery at the end of the lap"
            value={battery}
            laps={numbers}
            lines={[{ name: "Battery, MJ", values: charge, colour: "var(--road)" }]}
            kind="bars"
            height={150}
            format={one}
            lap={lap}
            onLap={choose}
          />
        </div>
      )}
      <div className="car-next">
        <LapTimes data={data} height={140} />
      </div>
    </>
  );
}

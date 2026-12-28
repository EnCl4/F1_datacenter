/**
 * "Setup": the settings of the drive, where else they were used and what differs in another
 * setup (R8.7). Never a sentence about time, and no lap time beside a difference (R8.8).
 */
import { useState, type ReactNode } from "react";
import { ask, useAnswer, type Drive, type Setups } from "../../calls";
import * as format from "../../format";
import { CarDrawing, type Callout } from "../../parts/CarDrawing";
import { Head } from "../../parts/Head";
import { Shown } from "../../parts/Shown";
import { Toggles } from "../../parts/Toggles";
import {
  circuitsText,
  differences,
  driveGroups,
  lapsText,
  nameSetups,
  SETTING_FIELDS,
  SETTINGS,
  setupOfDrive,
  type NamedSetup,
} from "./setups";
import { list } from "./values";

interface Props {
  drive: Drive;
  drives: readonly Drive[];
  children: ReactNode;
}

export function Setup(props: Props) {
  const answer = useAnswer(ask.setups());
  if (answer.data) return <Read {...props} setups={answer.data} />;
  return (
    <>
      <Head title="Setup">{props.children}</Head>
      <Shown answer={answer}>{() => null}</Shown>
    </>
  );
}

/** The settings written beside the car: field, place, side and name. */
const BESIDE: readonly (readonly [string, Callout["at"], Callout["side"], string])[] = [
  ["front_wing", "frontWing", "left", "Front wing"],
  ["front_anti_roll_bar", "frontAxle", "left", "Front anti-roll bar"],
  ["brake_bias", "middle", "left", "Brake bias, %"],
  ["rear_anti_roll_bar", "rearAxle", "left", "Rear anti-roll bar"],
  ["rear_wing", "rearWing", "left", "Rear wing"],
  ["front_suspension_height", "frontWing", "right", "Front ride height"],
  ["front_suspension", "frontAxle", "right", "Front suspension"],
  ["on_throttle", "middle", "right", "Differential on throttle, %"],
  ["rear_suspension", "rearAxle", "right", "Rear suspension"],
  ["rear_suspension_height", "rearWing", "right", "Rear ride height"],
];

const DIGITS = new Map(SETTINGS.flatMap(([, rows]) => rows.map(([field, , digits]) => [field, digits])));
const written = (setup: NamedSetup, field: string) => format.number(setup.values[field], DIGITS.get(field));

function Read({ drive, drives, children, setups }: Props & { setups: Setups }) {
  const [picked, setPicked] = useState<string | null>(null);
  const [against, setAgainst] = useState("");

  const all = nameSetups(setups.items, drives);
  const runs = setups.items.filter((r) => r.session_uid === drive.session_uid);
  const ofDrive = setupOfDrive(setups.items, drive);
  const mine = all.find((s) => s.id === (picked ?? ofDrive));
  const waiting =
    setups.waiting > 0 ? `Setups are still being read: ${format.plural(setups.waiting, "drive")} left.` : null;

  if (!mine) {
    return (
      <>
        <Head title={waiting ?? "No setup was recorded for this drive."}>{children}</Head>
      </>
    );
  }

  const other = all.find((s) => s.id === against && s.id !== mine.id) ?? null;
  const differ = other ? differences(mine, other) : new Set<string>();
  // The drive's setups in the order it used them.
  const used = [...new Set([...runs].sort((a, b) => a.from_lap - b.from_lap).map((r) => r.setup_id))]
    .map((id) => all.find((s) => s.id === id)!)
    .map((s) => ({ setup: s, laps: lapsText(runs.filter((r) => r.setup_id === s.id)) }));
  const lapsHere = (id: string) => used.find((u) => u.setup.id === id)?.laps;
  const counted = new Set(setups.items.map((r) => r.session_uid));
  const driveCount = drives.filter((d) => counted.has(d.session_uid)).length;
  const ofBest = drive.best_lap_number ?? Math.max(...runs.map((r) => r.to_lap));

  const callouts: Callout[] = BESIDE.map(([field, at, side, name]) => ({
    at,
    side,
    name,
    value: written(mine, field),
    note: differ.has(field) ? `${written(other!, field)} in ${other!.name}` : undefined,
    marked: differ.has(field),
  }));

  return (
    <>
      <Head
        title={`${mine.name}, used in ${format.plural(mine.drives.length, "drive")}.`}
        sub={
          <>
            At {circuitsText(mine)}. You have used {format.plural(all.length, "different setup")} in{" "}
            {format.plural(driveCount, "drive")} with a lap time.
          </>
        }
      >
        {children}
      </Head>
      {waiting && <p className="notice">{waiting}</p>}
      {used.length > 1 && (
        <div className="car-changed">
          <p>
            The setup changed during this drive:{" "}
            {list(used.map((u) => `${u.setup.name} on ${u.laps}`))}. This page starts with the setup of lap {ofBest}.
          </p>
          <div className="row">
            <span>Show</span>
            <Toggles
              label="Which setup of this drive"
              options={used.map((u) => [u.setup.id, `${u.setup.letter}, ${u.laps}`])}
              value={mine.id}
              onChange={setPicked}
              small
            />
          </div>
        </div>
      )}
      {all.length > 1 && (
        <div className="row car-compare">
          <span>Compare with</span>
          <Toggles
            label="Compare with"
            options={[
              ["", "Nothing"],
              ...all
                .filter((s) => s.id !== mine.id)
                .map((s): [string, string] => {
                  const here = lapsHere(s.id);
                  return [s.id, `${s.name} (${here ? `this drive, ${here}` : circuitsText(s)})`];
                }),
            ]}
            value={other?.id ?? ""}
            onChange={setAgainst}
            small
          />
        </div>
      )}
      <div className="two half car-setup">
        <div>
          <CarDrawing title={`Your car with the main settings of ${mine.name}`} callouts={callouts} />
          <div className="rule">
            <h2>Your drives with {mine.name}</h2>
            <table className="tight">
              <thead>
                <tr>
                  <th scope="col">Circuit</th>
                  <th scope="col">Type</th>
                  <th scope="col">Car type</th>
                  <th scope="col" className="n">
                    Drives
                  </th>
                  {!other && (
                    <th scope="col" className="n">
                      Best lap
                    </th>
                  )}
                </tr>
              </thead>
              <tbody>
                {driveGroups(mine, setups.items).map((group) => (
                  <tr key={group.key}>
                    <td>{group.circuit}</td>
                    <td>{group.type}</td>
                    <td>{group.carType}</td>
                    <td className="n r">{group.drives}</td>
                    {!other && <td className="n r">{format.lapTime(group.bestMs)}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        <div>
          <h2>
            {other ? `${differ.size} of ${SETTING_FIELDS.length} settings are different` : "All settings"}
          </h2>
          <p className="m s">
            {other
              ? "A setting that isn't the same in both says “differs”."
              : all.length > 1
                ? "Choose a setup above to see what is different."
                : "You have used one setup so far."}
          </p>
          <table className="tight">
            <thead>
              <tr>
                <th scope="col">Setting</th>
                <th scope="col" className="n">
                  {mine.name}
                </th>
                {other && (
                  <>
                    <th scope="col" className="n">
                      {other.name}
                    </th>
                    <th scope="col">
                      <span className="car-hidden">Same or not</span>
                    </th>
                  </>
                )}
              </tr>
            </thead>
            {SETTINGS.map(([group, rows]) => (
              <tbody key={group}>
                <tr>
                  <th scope="colgroup" colSpan={other ? 4 : 2} className="car-group">
                    {group}
                  </th>
                </tr>
                {rows.map(([field, name]) => {
                  const marked = differ.has(field);
                  return (
                    <tr key={field} data-setting={field}>
                      <td>{name}</td>
                      <td className={marked ? "n r car-mine" : "n r"}>{written(mine, field)}</td>
                      {other && (
                        <>
                          <td className={marked ? "n r" : "n r m"}>{written(other, field)}</td>
                          <td className="s">{marked ? "differs" : ""}</td>
                        </>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            ))}
          </table>
        </div>
      </div>
    </>
  );
}

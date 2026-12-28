import { useEffect, useMemo, useRef, useState } from "react";
import { ask, useAnswer, type Circuit, type Drive } from "../calls";
import { commonScale } from "../draw/geometry";
import { Outline } from "../draw/Map";
import { hasFullLap, monthsWithDrives, monthTotals, newBests } from "../drives";
import * as format from "../format";
import type { PageProps } from "../NewApp";
import { Head, Stat } from "../parts/Head";
import { calendarCells, circuitsOfDay, dayKey, monthsAround } from "./month/calendar";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** A day with several drives at one circuit, while the driver chooses. */
interface Choice {
  day: string;
  trackId: number;
}

const lapsOf = (drives: readonly Drive[]) =>
  format.plural(
    drives.reduce((sum, d) => sum + d.num_full_laps, 0),
    "lap",
  );

export function Month({ drive, drives: all, address, go }: PageProps) {
  // Hidden here too, as in the list of drives (R2.4).
  const drives = useMemo(() => all.filter(hasFullLap), [all]);
  const month = address.month ?? format.localMonth(drive.started_at);
  const circuits = useAnswer(ask.circuits());
  const outlines = useMemo(
    () => new Map(circuits.data?.items.map((c) => [c.track_id, c])),
    [circuits.data],
  );
  const [choice, setChoice] = useState<Choice | null>(null);

  const bests = newBests(drives, month);
  const better = drives.filter((d) => bests.has(d.session_uid)).reverse();
  const totals = monthTotals(drives, month);
  const { earlier, later } = monthsAround(monthsWithDrives(drives), month);
  const days = format.plural(totals.days, "day");

  const show = (to: string) => {
    setChoice(null);
    go({ month: to });
  };
  const open = (d: Drive) => go({ page: "drive", drive: d.session_uid });
  const chosen = choice?.day.startsWith(month)
    ? (circuitsOfDay(drives, choice.day).find((list) => list[0].track_id === choice.trackId) ??
      null)
    : null;

  return (
    <>
      <Head
        title={
          !totals.drives
            ? "No driving in this month."
            : better.length
              ? `${format.plural(better.length, "new best lap")} in ${days} of driving.`
              : `${days} of driving.`
        }
        sub={format.monthName(month)}
      >
        <button type="button" disabled={!earlier} onClick={() => show(earlier!)}>
          ← Earlier month
        </button>
        <button type="button" disabled={!later} onClick={() => show(later!)}>
          Later month →
        </button>
      </Head>

      {totals.drives ? (
        <div className="stats totals">
          <Stat label="Driving" value={format.minutes(totals.seconds)} />
          <Stat label="Drives" value={format.number(totals.drives)} />
          <Stat label="Full laps" value={format.number(totals.laps)} />
          <Stat label="Circuits" value={format.number(totals.circuits)} />
        </div>
      ) : null}

      <div className="cal">
        {WEEKDAYS.map((name) => (
          <div key={name} className="hd">
            {name}
          </div>
        ))}
        {calendarCells(month).map((day, i) => {
          if (day === null) return <div key={i} />;
          const key = dayKey(month, day);
          const list = circuitsOfDay(drives, key);
          return (
            <div key={i} className={list.length ? "on" : undefined}>
              <span className={list.length ? "r" : "m"}>{day}</span>
              {list.map((here) => {
                const [first] = here;
                const several = here.length > 1;
                const isNew = here.some((d) => bests.has(d.session_uid));
                const on = choice?.day === key && choice.trackId === first.track_id;
                return (
                  <button
                    key={first.track_id}
                    type="button"
                    className="dayb daydrive"
                    aria-expanded={several ? on : undefined}
                    onClick={() =>
                      several
                        ? setChoice(on ? null : { day: key, trackId: first.track_id })
                        : open(first)
                    }
                  >
                    <Thumb circuit={outlines.get(first.track_id)} />
                    <span>
                      {first.track_name}
                      <span className="m">
                        {lapsOf(here)}
                        {several ? `, ${here.length} drives` : ""}
                      </span>
                      {isNew ? <b className="newbest">new best</b> : null}
                    </span>
                  </button>
                );
              })}
            </div>
          );
        })}
      </div>

      {chosen ? (
        <Chooser
          key={`${choice!.day} ${choice!.trackId}`}
          drives={chosen}
          bests={bests}
          onOpen={open}
          onClose={() => setChoice(null)}
        />
      ) : null}

      {better.length ? (
        <section className="rule">
          <h2>New best laps</h2>
          <p className="m s">
            Faster than every earlier drive at the same circuit, with the same type and car type.
          </p>
          <DriveTable drives={better} bests={bests} onOpen={open} circuit />
        </section>
      ) : null}
    </>
  );
}

function Thumb({ circuit }: { circuit: Circuit | undefined }) {
  if (!circuit) return null;
  return (
    <span className="thumb">
      <Outline
        points={circuit.outline}
        perMetre={commonScale([circuit.outline], 30, 30)}
        width={34}
        height={34}
        line={2.5}
        colour="var(--ink)"
      />
    </span>
  );
}

/** The drives of one day at one circuit (R9.3). */
function Chooser({
  drives,
  bests,
  onOpen,
  onClose,
}: {
  drives: Drive[];
  bests: ReadonlySet<string>;
  onOpen: (d: Drive) => void;
  onClose: () => void;
}) {
  const box = useRef<HTMLElement>(null);
  // It is below the calendar: bring it, and the keyboard, to it.
  useEffect(() => {
    box.current?.scrollIntoView({ block: "nearest" });
    box.current?.querySelector<HTMLElement>("td button")?.focus();
  }, []);
  const close = () => {
    document.querySelector<HTMLElement>(".daydrive[aria-expanded='true']")?.focus();
    onClose();
  };
  return (
    <section
      ref={box}
      className="rule"
      onKeyDown={(event) => event.key === "Escape" && close()}
    >
      <div className="head">
        <h2>
          {drives[0].track_name}, {format.dayMonth(drives[0].started_at)}: choose a drive
        </h2>
        <button type="button" className="s" onClick={close}>
          Close
        </button>
      </div>
      <DriveTable drives={drives} bests={bests} onOpen={onOpen} />
    </section>
  );
}

function DriveTable({
  drives,
  bests,
  onOpen,
  circuit,
}: {
  drives: Drive[];
  bests: ReadonlySet<string>;
  onOpen: (d: Drive) => void;
  /** Show the circuit and the date, when the rows aren't all of one. */
  circuit?: boolean;
}) {
  return (
    <table className="tight">
      <thead>
        <tr>
          {circuit ? <th>Circuit</th> : null}
          <th>{circuit ? "Date" : "Start"}</th>
          <th>Type</th>
          <th>Car type</th>
          <th className="n">Full laps</th>
          <th className="n">Best lap</th>
          <th>
            <span className="unseen">Open</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {drives.map((d) => (
          <tr key={d.session_uid}>
            {circuit ? <td>{d.track_name}</td> : null}
            <td>{circuit ? format.dayShort(d.started_at) : format.clock(d.started_at)}</td>
            <td>{format.sessionType(d.session_type_name)}</td>
            <td>{d.car_type_name}</td>
            <td className="n">{format.number(d.num_full_laps)}</td>
            <td className="n">
              {format.lapTime(d.best_lap_ms)}
              {!circuit && bests.has(d.session_uid) ? <b> new best</b> : null}
            </td>
            <td className="n">
              <button
                type="button"
                className="s"
                aria-label={`Open the drive at ${d.track_name}, ${format.dayShort(
                  d.started_at,
                )} ${format.clock(d.started_at)}`}
                onClick={() => onOpen(d)}
              >
                Open
              </button>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
